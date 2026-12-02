"""Exercise full import, rollback and publication with controlled source responses."""
import json
from contextlib import closing
from datetime import datetime, date
from zoneinfo import ZoneInfo
import pytest
from fastapi.testclient import TestClient
from ifms import ingest, store, app, reconciliation as rec
from ifms.analytics import evidence


def setup_sources(monkeypatch, failures):
    # Exercise actual directory parsing and aggregation; no network claims.
    monkeypatch.setenv('IFMS_MIN_SCHOOLS','100')
    rows=['dbn,school_name,gradespan,zip,latitude,longitude']
    for b in 'MXKQR':
        for i in range(1,22): rows.append(f'01{b}{i:03},Fixture {b}{i},K-5,10002,40.7,-74')
    monkeypatch.setattr(ingest,'directory_download',lambda c: ('\n'.join(rows).encode(),'https://example.org/source','fixture.csv'))
    calls={}
    def stream(client, dataset, where, key, columns):
        y=int(where.split("'")[1][:4])
        if dataset=='h9gi-nx95':
            calls[y]=calls.get(y,0)+1
            yield {'collision_id':'abc','zip_code':'10002','latitude':40.7001,'longitude':-74,'number_of_pedestrians_injured':2 if calls[y]<=failures.get(y,0) else 1}
        else:
            yield {'unique_id':'p01','collision_id':'abc','person_age':8,'person_injury':'Injured'}
    monkeypatch.setattr(ingest,'stream',stream)
    return calls


def test_transient_mismatch_retries_only_affected_year(monkeypatch):
    y=datetime.now(ZoneInfo('America/New_York')).year-1
    calls=setup_sources(monkeypatch,{y:1})
    assert ingest.refresh('live',years_back=4)
    assert calls[y]==2 and all(v==1 for k,v in calls.items() if k!=y)
    with closing(store.reader()) as c:
        m=store.meta(c); assert rec.policy_ok(m) and not m['withheld_traffic_periods']; assert evidence(c)['checks_passed']
        assert c.execute("SELECT ped_injured FROM traffic WHERE scope='city' AND year=?",(y,)).fetchone()[0]==1
    report=json.loads((store.DATA/'traffic-reconciliation.json').read_text()); assert report['state']=='published'
    item=next(r for r in report['periods'] if r['year']==y)
    assert [a['person_minus_crash_injury_count'] for a in item['attempts']]==[-1,0]


def test_persistent_disagreement_withholds_period_across_every_api(monkeypatch):
    y=datetime.now(ZoneInfo('America/New_York')).year-1
    calls=setup_sources(monkeypatch,{y:99})
    assert ingest.refresh('live',years_back=4)
    assert calls[y]==2
    with closing(store.reader()) as c:
        m=store.meta(c); assert rec.policy_ok(m); assert y not in m['years']; assert m['withheld_traffic_periods'][0]['year']==y
        assert c.execute('SELECT count(*) FROM traffic WHERE year=?',(y,)).fetchone()[0]==0
        assert evidence(c)['checks_passed']
    monkeypatch.setenv('IFMS_REQUIRE_LIVE','1')
    with TestClient(app.app) as client:
        assert client.get('/api/v1/ready').status_code==200
        assert client.get('/api/v1/evidence.csv',params={'year':y}).status_code==422
        assert client.get('/api/v1/research',params={'year':y}).status_code==422
        r=client.get('/api/v1/schools',params={'zip':'10002','sort':'auto'}).json()
        assert y not in r['ranking']['traffic_years']
        assert y not in [v['year'] for v in client.get('/api/v1/schools/01M001').json()['nearby']]
        assert client.get('/api/v1/status').json()['release']['withheld_traffic_periods'][0]['year']==y
        assert y not in [v['year'] for v in client.get('/api/v1/areas/10002/metrics').json()['items']]
    assert json.loads((store.DATA/'traffic-reconciliation.json').read_text())['state']=='published_with_exclusions'


def test_too_few_complete_years_retains_previous_database(monkeypatch):
    y=datetime.now(ZoneInfo('America/New_York')).year-1
    setup_sources(monkeypatch,{})
    assert ingest.refresh('live',years_back=1)
    before=store.DB.read_bytes()
    setup_sources(monkeypatch,{y:99})
    assert not ingest.refresh('live',years_back=1)
    assert store.DB.read_bytes()==before
    assert json.loads((store.DATA/'traffic-reconciliation.json').read_text())['state']=='rejected'


def test_non_reconciliation_failure_is_not_silently_withheld(monkeypatch):
    setup_sources(monkeypatch,{})
    assert ingest.refresh('live',years_back=1)
    before=store.DB.read_bytes()
    monkeypatch.setattr(ingest,'rollup',lambda *args: (_ for _ in ()).throw(ValueError('malformed publisher response')))
    assert not ingest.refresh('live',years_back=1)
    assert store.DB.read_bytes()==before


@pytest.mark.parametrize('tamper',['missing_year','invented_delta','overlap','drop_attempt','invalid_end','manifest_count'])
def test_corrupted_manifest_detected(monkeypatch,tamper):
    y=datetime.now(ZoneInfo('America/New_York')).year-1
    setup_sources(monkeypatch,{y:99})
    assert ingest.refresh('live',years_back=4)
    with closing(store.connect()) as c:
        m=store.meta(c)
        if tamper=='missing_year': m['withheld_traffic_periods']=[]
        elif tamper=='invented_delta': m['withheld_traffic_periods'][0]['attempts'][0]['person_minus_crash_injury_count']=0
        elif tamper=='overlap': m['years'].append(y);m['years'].sort()
        elif tamper=='drop_attempt': m['withheld_traffic_periods'][0]['attempts'].pop()
        elif tamper=='invalid_end': m['traffic_coverage'][0]['end_exclusive']='2000-01-01'
        elif tamper=='manifest_count': m['traffic_coverage'][0]['crashes']+=1
        store.setmeta(c,**m)
        assert not evidence(c)['checks_passed']

@pytest.mark.parametrize('delta,expected',[(0,True),(1,False),(-1,False)])
def test_independent_injury_aggregate_check(monkeypatch,delta,expected):
    from ifms import verify
    def fake(client,ds,**kwargs):
        return [{'n':'5','injuries':'2'}] if ds=='h9gi-nx95' else [{'person_injury':' Injured ','n':str(2+delta)},{'person_injury':'Unspecified','n':str(2-delta)}]
    monkeypatch.setattr(verify,'soda',fake)
    r=verify.injury_cross_check({'release':{'traffic_coverage':[{'year':2025,'end_exclusive':'2026-01-01','crashes':5,'pedestrian_person_rows':4,'injured_pedestrians':2,'crash_table_reported_pedestrian_injuries':2}]}})
    assert len(r)==1 and r[0]['passed']==expected


def test_strict_mode_refuses_any_withheld_period(monkeypatch):
    y=datetime.now(ZoneInfo('America/New_York')).year-1
    setup_sources(monkeypatch,{y:99})
    monkeypatch.setenv('IFMS_STRICT_RECONCILIATION','1')
    assert not ingest.refresh('live',years_back=4)
    assert not store.DB.exists()
    report=json.loads((store.DATA/'traffic-reconciliation.json').read_text())
    assert report['state']=='rejected'
    assert next(x for x in report['periods'] if x['year']==y)['state']=='withheld'
