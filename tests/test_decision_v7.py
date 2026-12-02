import csv, io, json, hashlib, math
from contextlib import closing
import pytest
from fastapi.testclient import TestClient
from ifms import ingest, store, decision, education_sync, ranking
from ifms.app import app
from ifms.education_sources import SOURCE
from test_reconciliation import setup_sources

@pytest.fixture
def client():
    assert ingest.refresh('demo')
    with TestClient(app) as c:yield c

def sqr_notes(key='attendance_k8_all',label='Average Student Attendance (EMS)',typ='Elementary',n=40):
    return f'SQR EMS schoolwide aggregate; publisher variable {key} ({label}); proportion converted to percent; reported school type: {typ}. Published denominator: {n}.'

def insert(c,sid,key,period,value,notes=None,status='available',source=SOURCE):
    c.execute('INSERT OR REPLACE INTO education VALUES (?,?,?,?,?,?,?)',(sid,key,period,value,status,source,notes or sqr_notes()))

def test_passport_digest_and_coverage(client):
    r=client.get('/api/v1/schools/D001/passport');assert r.status_code==200;p=r.json()
    assert p['mode']=='demo' and p['available_count']==p['indicator_count']==10 and p['coverage_pct']==100
    assert sum(x['default_weight'] for x in p['indicators'])==100
    assert p['school']['id']=='D001' and p['traffic_years']==[2023,2024,2025]
    digest=p.pop('evidence_sha256');assert hashlib.sha256(json.dumps(p,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()==digest
    assert client.get('/api/v1/schools/D001/passport').json()['evidence_sha256']==digest

@pytest.mark.parametrize('kind',['missing','suppressed','duplicate','bad_source','invalid_value','bad_point','missing_traffic_year'])
def test_passport_fails_closed(client,kind):
    with closing(store.connect()) as c, c:
        if kind=='missing':c.execute("DELETE FROM education WHERE school_id='D001' AND metric='ela_proficiency'")
        elif kind=='suppressed':c.execute("UPDATE education SET status='suppressed',value=NULL WHERE school_id='D001' AND metric='ela_proficiency'")
        elif kind=='duplicate':c.execute("INSERT INTO education SELECT school_id,metric,'2024-25',value,status,source_url,notes FROM education WHERE school_id='D001' AND metric='ela_proficiency'")
        elif kind=='bad_source':c.execute("UPDATE education SET source_url='javascript:alert(1)' WHERE school_id='D001' AND metric='ela_proficiency'")
        elif kind=='invalid_value':c.execute("UPDATE education SET value=101 WHERE school_id='D001' AND metric='ela_proficiency'")
        elif kind=='bad_point':c.execute("UPDATE schools SET lat=0 WHERE id='D001'")
        else:c.execute("DELETE FROM traffic WHERE scope='school' AND entity='D001' AND radius=500 AND year=2025")
    p=client.get('/api/v1/schools/D001/passport').json();key='traffic' if kind in ('bad_point','missing_traffic_year') else 'ela_proficiency'
    item=next(x for x in p['indicators'] if x['key']==key)
    assert item['value'] is None and p['available_count']==9
    if kind=='duplicate':assert item['status']=='ambiguous_period'
    if kind=='suppressed':assert item['status']=='suppressed'
    if kind=='bad_source':assert item['source_url'] is None

@pytest.mark.parametrize('period',['2025','2024-26','not-a-year'])
def test_invalid_passport_period(client,period):
    assert client.get('/api/v1/schools/D001/passport',params={'period':period}).status_code==422

@pytest.mark.parametrize('path',['/api/v1/schools/not-real/passport','/api/v1/schools/not-real/history','/api/v1/decision?ids=D001,not-real'])
def test_unknown_school(client,path):assert client.get(path).status_code==404

@pytest.mark.parametrize('ids',['D001','D001,D001','D001,D002,D003,D004,D005'])
def test_shortlist_bounds(client,ids):assert client.get('/api/v1/decision',params={'ids':ids}).status_code==422

def test_report_matches_actual_rank_and_csv(client):
    r=client.get('/api/v1/decision',params={'ids':'D001,D006','priorities':'55,20,10,10,5'}).json()
    q=client.get('/api/v1/schools',params={'zip':'10002','sort':'family_match','priorities':'55,20,10,10,5'}).json()
    assert r['ranking']['weights']==q['ranking']['weights']
    assert [(s['id'],s['ranking']['score']) for s in r['items']]==[(s['id'],s['ranking']['score']) for s in q['items']]
    assert all(p['release_id']==r['release_id'] for p in r['passports'])
    assert len(r['tradeoffs'])==2 and all(t['comparable'] for t in r['tradeoffs'])
    export=client.get('/api/v1/decision.csv',params={'ids':'D001,D006','priorities':'55,20,10,10,5'})
    assert export.status_code==200 and 'ifms-family-evidence.csv' in export.headers['content-disposition']
    rows=list(csv.DictReader(io.StringIO(export.text)));assert len(rows)==20
    for s in r['items']:
        actual={x['key']:x for x in s['ranking']['components']}
        for row in [x for x in rows if x['school_id']==s['id']]:
            assert row['mode']=='demo' and row['release_id']==r['release_id']
            assert float(row['value'])==actual[row['indicator']]['value'] and int(row['applied_weight'])==actual[row['indicator']]['weight']
    assert client.get('/api/v1/decision?ids=D001,D006&priorities=0,0,0,0,0').status_code==422

def test_legacy_fallback_csv_includes_applied_survey_safety(client):
    with closing(store.connect()) as c,c:
        c.execute("DELETE FROM education WHERE metric IN ('growth_ela','cafeteria_clear','teacher_safety','attendance_rate','family_trust','instruction_support')")
    r=client.get('/api/v1/decision?ids=D001,D006').json();assert r['ranking']['mode']=='balanced'
    rows=list(csv.DictReader(io.StringIO(client.get('/api/v1/decision.csv?ids=D001,D006').text)))
    assert len(rows)==22 and all(int(x['applied_weight'])==25 for x in rows if x['indicator']=='survey_safety')
    for s in r['items']:assert sum(int(x['applied_weight']) for x in rows if x['school_id']==s['id'])==100

def test_unranked_not_pareto_dominated(client):
    with closing(store.connect()) as c,c:
        c.execute("DELETE FROM education WHERE school_id='D001'");c.execute("DELETE FROM traffic WHERE scope='school' AND entity='D001'")
    r=client.get('/api/v1/decision?ids=D001,D006').json()
    assert r['ranking']['ranked']==0 and all(x['non_dominated'] is None for x in r['tradeoffs'])

def test_tradeoff_uses_direction_and_zero_weight():
    def school(id,a,b,c):return {'id':id,'ranking':{'score':50,'components':[{'key':'ela','value':a,'weight':50,'higher_is_preferred':True},{'key':'class','value':b,'weight':50,'higher_is_preferred':False},{'key':'other','value':c,'weight':0,'higher_is_preferred':True}]}}
    items=[school('a',90,20,0),school('b',80,25,100),school('c',95,30,0),school('d',90,20,10)]
    r={x['school_id']:x for x in decision.tradeoffs(items)}
    assert r['b']['dominated_by']==['a','d'];assert r['a']['non_dominated'] and r['c']['non_dominated'] and r['d']['non_dominated']

def test_history_preserves_gaps_and_definition_guard(client):
    with closing(store.connect()) as c,c:
        c.execute("DELETE FROM education WHERE school_id='D001'")
        insert(c,'D001','attendance_rate','2021–2022',80)
        insert(c,'D001','attendance_rate','2023–2024',90)
        insert(c,'D001','attendance_rate','2024–2025',92)
        insert(c,'D001','ela_proficiency','2023–2024',72,sqr_notes('ela','ELA Percent Proficient'))
        insert(c,'D001','ela_proficiency','2024–2025',88,sqr_notes('ela','ELA Percent Proficient'))
    r=client.get('/api/v1/schools/D001/history').json();a=next(x for x in r['series'] if x['key']=='attendance_rate');ela=next(x for x in r['series'] if x['key']=='ela_proficiency')
    assert r['periods']==['2021–2022','2022–2023','2023–2024','2024–2025']
    assert a['points'][1]['value'] is None and a['observed_change']['difference_pp']==2 and a['points'][-1]['denominator']['value']==40
    assert ela['observed_change'] is None
    report=client.get('/api/v1/history').json();pair=next(x for x in report['pairs'] if x['to']=='2024–2025');assert pair['matched']==1 and pair['areas'][0]['median_pp']==2
    assert not report['panel']['available']
    with closing(store.connect()) as c,c:insert(c,'D001','attendance_rate','2024–2025',92,sqr_notes(typ='K-8'))
    r=client.get('/api/v1/schools/D001/history').json();assert next(x for x in r['series'] if x['key']=='attendance_rate')['observed_change'] is None

def test_real_mode_review_contract_and_traffic_window(monkeypatch):
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with closing(store.connect()) as c,c:
        sid=c.execute('SELECT id FROM schools LIMIT 1').fetchone()[0]
        insert(c,sid,'growth_ela','2024–2025',90,'unsupported change from schoolwide test percentages')
        insert(c,sid,'attendance_rate','2024–2025',93)
    with TestClient(app) as client:
        p=client.get(f'/api/v1/schools/{sid}/passport').json();growth=next(x for x in p['indicators'] if x['key']=='growth_ela');assert growth['status']=='requires_review' and growth['value'] is None
        assert len(p['traffic_years'])<=3
        h=client.get(f'/api/v1/schools/{sid}/history').json()
        with closing(store.reader()) as c:m=store.meta(c)
        complete={y['year'] for y in m['traffic_coverage'] if y['end_exclusive']==f"{y['year']+1}-01-01"}
        assert all(x['complete_calendar_year']==(x['year'] in complete) for x in h['traffic'])

def test_manifest_history_and_public_sources(client):
    with closing(store.connect()) as c,c:
        c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',('school_quality',json.dumps({'report_year':2025,'core_complete_schools':7})))
        education_sync.import_source(c,[],{'report_year':2024,'core_complete_schools':6})
        education_sync.import_source(c,[],{'report_year':2023,'core_complete_schools':5})
    s=client.get('/api/v1/sources').json();assert set(s['education_year_manifests'])=={'2023','2024','2025'}
    assert s['education_year_manifests']['2025']['core_complete_schools']==7

def test_panel_known_association_and_no_within_variation(monkeypatch):
    import numpy as np
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    rng=np.random.default_rng(42)
    periods=['2022–2023','2023–2024','2024–2025'];
    with closing(store.connect()) as c,c:
        ids=[r[0] for r in c.execute('SELECT id FROM schools ORDER BY id LIMIT 60')]
        for i,sid in enumerate(ids):
            base=rng.uniform(75,83)
            for j,p in enumerate(periods):
                eni=float(rng.uniform(10,70));att=base+j*.8+2*eni/10+float(rng.normal(0,.1))
                insert(c,sid,'attendance_rate',p,att);insert(c,sid,'economic_need',p,eni,sqr_notes('eni','Economic Need Index'))
    with closing(store.reader()) as c:
        r=decision.panel_attendance(c);assert r['available'] and r['schools']==60 and r['observations']==180 and r['periods']==periods
        assert r['estimate']==pytest.approx(2,abs=.05) and r['standard_error']>0 and r['ci_low']<r['ci_high']
    with closing(store.connect()) as c,c:c.execute("UPDATE education SET value=50 WHERE metric='economic_need'")
    with closing(store.reader()) as c:assert not decision.panel_attendance(c)['available']

@pytest.mark.parametrize('route',['/decision','/nearby','/family-report','/passport/D001','/history/D001','/trends','/static/decision.js'])
def test_new_pages_and_security(client,route):
    r=client.get(route);assert r.status_code==200 and "script-src 'self'" in r.headers['content-security-policy']

@pytest.mark.parametrize('metric',decision.MAP_LAYERS)
def test_map_layers_actual_values_and_citywide_scale(client,metric):
    r=client.get('/api/v1/map/evidence',params={'metric':metric}).json();assert r['available_count']==r['mapped_count']==8
    assert r['scale_min']==min(x['value'] for x in r['items']) and r['scale_max']==max(x['value'] for x in r['items'])
    q=client.get('/api/v1/map/evidence',params={'metric':metric,'borough':'Queens'}).json();assert q['period']==r['period'] and q['scale_min']==r['scale_min'] and q['scale_max']==r['scale_max']
    p=client.get('/api/v1/schools/D001/passport').json();assert next(x for x in r['items'] if x['id']=='D001')['value']==next(x for x in p['indicators'] if x['key']==metric)['value']

def test_map_layer_missing_and_invalid(client):
    with closing(store.connect()) as c,c:
        c.execute("UPDATE education SET status='suppressed',value=NULL WHERE school_id='D001' AND metric='attendance_rate'")
        c.execute("UPDATE schools SET lat=0 WHERE id='D006'")
    r=client.get('/api/v1/map/evidence').json();assert r['mapped_count']==7 and r['available_count']==6
    assert next(x for x in r['items'] if x['id']=='D001')['value'] is None and not any(x['id']=='D006' for x in r['items'])
    assert client.get('/api/v1/map/evidence?metric=economic_need').status_code==422

def test_history_batch_refuses_missing_release(tmp_path):
    import subprocess,sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[1];out=tmp_path/'report.json';data=tmp_path/'no-release'
    r=subprocess.run([sys.executable,str(root/'scripts/sync_history.py'),'--data-dir',str(data),'--output',str(out)],capture_output=True,text=True)
    assert r.returncode==1 and not data.exists();rep=json.loads(out.read_text());assert not rep['passed'] and not rep['completed_years']

def test_history_batch_local_missing_files_no_write(tmp_path):
    import subprocess,sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[1];out=tmp_path/'report.json';data=tmp_path/'data';data.mkdir();db=data/'release.sqlite';db.write_bytes(b'do not touch')
    r=subprocess.run([sys.executable,str(root/'scripts/sync_history.py'),'--data-dir',str(data),'--local-dir',str(tmp_path),'--output',str(out)],capture_output=True,text=True)
    assert r.returncode==1 and db.read_bytes()==b'do not touch';rep=json.loads(out.read_text());assert not rep['completed_years'] and 'Local-only mode' in rep['error']

def test_history_batch_imports_and_refresh_retains_year_manifests(monkeypatch,tmp_path):
    import subprocess,sys
    from pathlib import Path
    from test_education_v4 import rows
    from ifms.education_sources import COLS
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with closing(store.reader()) as c:
        ids={r[0] for r in c.execute('SELECT id FROM schools')};before=[tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]
    local=tmp_path/'history';local.mkdir()
    for year in (2023,2024,2025):
        data=rows(ids)
        for r in data:r.update(school_year=str(year-1),report_year=str(year))
        with (local/f'sqr-{year}.csv').open('w') as f:w=csv.DictWriter(f,fieldnames=COLS);w.writeheader();w.writerows(data)
    root=Path(__file__).resolve().parents[1];out=tmp_path/'history-report.json'
    r=subprocess.run([sys.executable,str(root/'scripts/sync_history.py'),'--data-dir',str(store.DATA),'--local-dir',str(local),'--years','2023','2024','2025','--output',str(out)],capture_output=True,text=True)
    assert r.returncode==0,r.stdout+r.stderr
    assert json.loads(out.read_text())['completed_years']==[2023,2024,2025]
    with closing(store.reader()) as c:
        assert c.execute('SELECT count(*) FROM education').fetchone()[0]==3*525
        assert [tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]==before
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with TestClient(app) as h:
        manifests=h.get('/api/v1/sources').json()['education_year_manifests'];assert set(manifests)=={'2023','2024','2025'}
        passport=h.get('/api/v1/schools/01M001/passport',params={'period':'2022–2023'}).json();assert passport['academic_source_manifest']['report_year']==2023
        assert len(passport['academic_source_manifest']['source_sha256'])==64
        assert h.get('/api/v1/history').json()['pairs'][0]['matched']==105
    # Failed old-year file cannot wipe out history or the current report.
    (local/'sqr-2023.csv').write_text('invalid CSV');saved=store.DB.read_bytes()
    r=subprocess.run([sys.executable,str(root/'scripts/sync_history.py'),'--data-dir',str(store.DATA),'--local-dir',str(local),'--years','2023','--output',str(out)],capture_output=True,text=True)
    assert r.returncode==1 and store.DB.read_bytes()==saved
