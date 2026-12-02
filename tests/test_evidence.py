import csv, io, json, os, math
from datetime import datetime
from contextlib import closing
import pytest
from fastapi.testclient import TestClient
from ifms import store, ingest, app as web
from ifms.analytics import age_bounds, annual, evidence
from ifms.demo import create

@pytest.fixture
def env(tmp_path,monkeypatch):
    for module in (store,ingest,web):
        monkeypatch.setattr(module,'DATA',tmp_path); monkeypatch.setattr(module,'DB',tmp_path/'release.sqlite')
    monkeypatch.delenv('IFMS_REQUIRE_LIVE',raising=False);monkeypatch.delenv('IFMS_AUTO_REFRESH',raising=False)
    return tmp_path

@pytest.fixture
def client(env):
    assert ingest.refresh('demo')
    with TestClient(web.app) as c: yield c

@pytest.mark.parametrize('total,known,children,lo,hi',[(10,8,2,20,40),(0,0,0,None,None),(10,0,0,0,100),(10,10,2,20,20),(3,2,1,33.33,66.67)])
def test_missing_age_sensitivity(total,known,children,lo,hi):
    r=age_bounds(dict(ped_injured=total,known_age=known,child_injured=children))
    assert (r['minimum_pct'],r['maximum_pct'])==(lo,hi)
    assert r['unknown_age']==total-known

def test_yoy_rejects_partial_zero_and_gaps():
    def row(y,n):return dict(year=y,crashes=n,ped_crashes=0,ped_injured=0,known_age=0,child_injured=0)
    r=annual([row(2020,0),row(2021,10),row(2022,15),row(2024,20),row(2025,30)],{2020,2021,2022,2024})
    assert [x['year_over_year_crash_change_pct'] for x in r]==[None,None,50,None,None]

def test_evidence_csv_and_hash(client):
    report=client.get('/api/v1/evidence').json(); assert report['checks_passed']; assert len(report['aggregate_sha256'])==64
    assert report['aggregate_sha256']==client.get('/api/v1/evidence').json()['aggregate_sha256']
    r=client.get('/api/v1/evidence.csv?year=2025'); assert r.status_code==200; assert 'attachment' in r.headers['content-disposition']
    rows=list(csv.DictReader(io.StringIO(r.text)));assert rows and all(x['mode']=='demo' and x['release_id']=='demo-v1' for x in rows)
    assert int(next(x['crashes'] for x in rows if x['scope']=='city'))==sum(int(x['crashes']) for x in rows if x['scope']=='zip')
    assert client.get('/api/v1/evidence.csv?year=1990').status_code==422

def test_corruption_detected(env):
    assert ingest.refresh('demo')
    with closing(store.connect(env/'release.sqlite')) as c:
        c.execute("UPDATE traffic SET crashes=999999 WHERE scope='school' AND radius=250");c.commit()
        assert not evidence(c)['checks_passed']

def test_demo_blocked_in_production(client,monkeypatch):
    monkeypatch.setenv('IFMS_REQUIRE_LIVE','1')
    for endpoint in ['/api/v1/schools','/api/v1/research','/api/v1/ready','/api/v1/evidence','/api/v1/evidence.csv?year=2025']:
        assert client.get(endpoint).status_code==503
    assert not ingest.refresh('demo')

def test_prevent_downgrade(env):
    assert ingest.refresh('demo')
    with closing(store.connect(env/'release.sqlite')) as c: store.setmeta(c,mode='live',traffic_available=True);c.commit()
    before=(env/'release.sqlite').read_bytes()
    assert not ingest.refresh('live',directory_only=True)
    assert not ingest.refresh('demo')
    assert (env/'release.sqlite').read_bytes()==before

def test_keyset_multi_page(monkeypatch):
    monkeypatch.setattr(ingest,'PAGE',2); calls=[]
    def soda(client,ds,**kw):
        calls.append(kw)
        if 'count(*)' in kw['$select']:return [{'n':3}]
        return [{'collision_id':1},{'collision_id':2}] if 'collision_id >' not in kw['$where'] else [{'collision_id':3}]
    monkeypatch.setattr(ingest,'soda',soda)
    assert [r['collision_id'] for r in ingest.stream(None,'test','1=1','collision_id','collision_id')]==[1,2,3]
    assert "collision_id > '2'" in calls[-1]['$where']

def test_duplicate_page_fails(monkeypatch):
    monkeypatch.setattr(ingest,'soda',lambda client,ds,**kw:[{'n':2}] if 'count(*)' in kw['$select'] else [{'collision_id':1},{'collision_id':1}])
    with pytest.raises(ValueError,match='Duplicate'): list(ingest.stream(None,'test','1=1','collision_id','collision_id'))

def test_full_live_code_path_with_synthetic_source_responses(env,monkeypatch):
    # Exercises the production importer path; source responses are synthetic, NOT live verification.
    monkeypatch.setenv('IFMS_MIN_SCHOOLS','100')
    rows=['dbn,school_name,gradespan,zip,latitude,longitude']
    for b in 'MXKQR':
        for i in range(1,22):rows.append(f'01{b}{i:03},Fixture {b}{i},K-5,10002,40.7,-74')
    monkeypatch.setattr(ingest,'directory_download',lambda c: ('\n'.join(rows).encode(),'https://example.org/source','fixture.csv'))
    def stream(client,dataset,where,key,columns):
        if dataset=='h9gi-nx95':
            yield {'collision_id':1,'zip_code':'10002','latitude':40.7001,'longitude':-74,'number_of_pedestrians_injured':2}
            yield {'collision_id':2,'zip_code':'','latitude':None,'longitude':None}
        else:
            yield {'unique_id':1,'collision_id':1,'person_age':7,'person_injury':'Injured'}
            yield {'unique_id':2,'collision_id':1,'person_age':None,'person_injury':'Injured'}
    monkeypatch.setattr(ingest,'stream',stream)
    assert ingest.refresh('live',years_back=1)
    with closing(store.reader()) as c:
        r=evidence(c); assert r['checks_passed'] and r['release']['school_count']==105
        assert all(x['crashes']==2 and x['age_sensitivity']['unknown_age']==1 for x in r['city'])
        assert all(x['person_minus_crash_injury_count']==0 for x in r['release']['traffic_coverage'])
        assert all(len(x['crash_projection_sha256'])==64 for x in r['release']['traffic_coverage'])
    with TestClient(web.app) as c: assert c.get('/api/v1/schools?q=Fixture&limit=1').json()['total']==105

def test_spatial_distance_units():
    assert ingest.haversine(40.7,-74,40.7,-74)==0
    assert 110<ingest.haversine(40.7,-74,40.701,-74)<112
    assert ingest.haversine(40.7,-74,40.7,-73.996)>250

@pytest.mark.parametrize('route',['/','/schools','/schools/D001','/compare','/map','/research','/methodology','/status','/about'])
def test_html_routes(client,route):
    r=client.get(route);assert r.status_code==200 and 'iFindMySchool' in r.text and '/static/app.js' in r.text

def test_orphan_pedestrian_source_rejected(env,monkeypatch):
    c=store.init(env/'orphan.sqlite')
    def stream(client,dataset,where,key,columns):
        if dataset=='h9gi-nx95': yield {'collision_id':1,'zip_code':'10002'}
        else: yield {'unique_id':1,'collision_id':999,'person_age':7,'person_injury':'Injured'}
    monkeypatch.setattr(ingest,'stream',stream)
    with pytest.raises(ValueError,match='unmatched collision IDs'): ingest.rollup(c,None,2025,'2026-01-01')
    c.close()

def test_crosscheck_detects_publisher_revision(monkeypatch):
    from ifms import verify
    monkeypatch.setattr(verify,'soda',lambda client,ds,**kw:[{'n': 4 if ds=='h9gi-nx95' else 3}])
    r=verify.cross_check({'release':{'traffic_coverage':[{'year':2025,'end_exclusive':'2026-01-01','crashes':4,'pedestrian_person_rows':2}]}})
    assert [x['passed'] for x in r]==[True,False]

def test_missing_coords_are_not_fabricated(env,monkeypatch):
    row={'dbn':'01M001','schoolname':'No point','gradespan':'K-5','zipcode':'10002','latitude':'0','longitude':'0'}
    s=ingest.parse_school(row);assert s[7:9]==(None,None)
