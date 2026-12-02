from pathlib import Path
from contextlib import closing
import json
import pytest
from fastapi.testclient import TestClient
from ifms import store, ingest, app as web
from ifms.demo import create

@pytest.fixture
def env(tmp_path,monkeypatch):
    for module in (store,ingest,web):
        monkeypatch.setattr(module,'DATA',tmp_path)
        monkeypatch.setattr(module,'DB',tmp_path/'release.sqlite')
    monkeypatch.delenv('IFMS_AUTO_REFRESH',raising=False)
    return tmp_path

@pytest.fixture
def client(env):
    assert ingest.refresh('demo')
    with TestClient(web.app) as c: yield c

def test_no_data(env):
    with TestClient(web.app) as c:
        assert c.get('/').status_code==200
        assert c.get('/api/v1/ready').status_code==503
        assert c.get('/api/v1/schools').status_code==503
        assert c.get('/api/v1/status').json()['release'] is None

def test_search_and_pagination(client):
    r=client.get('/api/v1/schools?borough=Queens&grade=K&limit=1').json()
    assert r['total']==2 and len(r['items'])==1
    assert client.get('/api/v1/schools?q=10002').json()['total']==2
    assert client.get('/api/v1/schools?q=%25').json()['total']==0
    assert client.get('/api/v1/schools?limit=101').status_code==422

def test_school_metrics(client):
    r=client.get('/api/v1/schools/D001?radius=250').json()
    assert r['release']['mode']=='demo' and len(r['nearby'])==3
    assert all(x['radius']==250 for x in r['nearby'])
    assert all(x['child_injured']<=x['known_age']<=x['ped_injured'] for x in r['nearby'])
    assert client.get('/api/v1/schools/D001?radius=100').status_code==422
    assert client.get('/api/v1/schools/missing').status_code==404

def test_compare(client):
    assert len(client.get('/api/v1/compare?ids=D001,D002').json()['items'])==2
    assert client.get('/api/v1/compare?ids=D001,D001').status_code==422
    assert client.get('/api/v1/compare?ids=D001,D002,D003,D004,D005').status_code==422

def test_research_and_sources(client):
    r=client.get('/api/v1/research').json()
    assert len(r['city'])==3 and r['year']==2025
    assert r['zip_counts']==sorted(r['zip_counts'],key=lambda x:(-x['crashes'],x['entity']))
    assert client.get('/api/v1/sources').json()['items'][0]['details']['state']=='demo'
    assert client.get('/api/v1/map/schools?borough=Queens').json()['items'][0]['borough']=='Queens'

def test_no_public_person_records(client):
    assert client.get('/api/v1/persons').status_code==404
    assert client.get('/api/v1/schools').headers['cache-control']=='no-store'
    assert 'frame-ancestors' in client.get('/').headers['content-security-policy']

def test_grade_parser():
    assert ingest.grade_tokens('PK–8')==set(range(-1,9))
    assert ingest.grade_tokens('0K,01,02,03,04,05')==set(range(6))
    assert ingest.grade_tokens('6-8')=={6,7,8}
    row={'dbn':'01M123','schoolname':'Example','gradespan':'K–5','postcode':'10002','latitude':40.7,'longitude':-73.9}
    assert ingest.parse_school(row)[2:6]==('Manhattan','10002','01','K–5')
    assert ingest.parse_school({**row,'gradespan':'6-8'}) is None
    assert ingest.parse_school({**row,'gradespan':''}) is None

def test_zero_denominators():
    r=store.traffic_dict(dict(crashes=0,ped_crashes=0,ped_injured=0,known_age=0,child_injured=0))
    assert r['pedestrian_crash_share'] is None and r['child_injury_share'] is None and r['age_coverage'] is None

def test_refresh_failure_retains_last_release(env,monkeypatch):
    assert ingest.refresh('demo'); p=env/'release.sqlite'; before=p.read_bytes()
    def fail(*a): raise ValueError('schema changed')
    monkeypatch.setattr(ingest,'load_directory',fail)
    assert not ingest.refresh('live')
    assert p.read_bytes()==before and store.status()['state']=='failed'

def test_rollup_deduplicates_and_excludes_unknown_age(env,monkeypatch):
    c=store.init(env/'rollup.sqlite')
    c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',('01M001','Fixture','Manhattan','10002','01','K-5','',40.7,-74,None,None,''))
    def rows(client,dataset,where,key,columns):
        if dataset=='h9gi-nx95':
            yield {'collision_id':'1','zip_code':'10002','latitude':'40.7001','longitude':'-74','number_of_pedestrians_injured':'2'}
            yield {'collision_id':'2','zip_code':'10002','latitude':'40.9','longitude':'-74'}
        else:
            yield {'unique_id':'1','collision_id':'1','person_age':'7','person_injury':'Injured'}
            yield {'unique_id':'2','collision_id':'1','person_age':'','person_injury':'Injured'}
    monkeypatch.setattr(ingest,'stream',rows)
    coverage=ingest.rollup(c,None,2025,'2026-01-01')
    r=store.traffic_dict(c.execute("SELECT * FROM traffic WHERE scope='zip'").fetchone())
    assert (r['crashes'],r['ped_crashes'],r['ped_injured'],r['known_age'],r['child_injured'])==(2,1,2,1,1)
    assert r['age_coverage']==50 and r['child_injury_share']==100
    assert c.execute("SELECT crashes FROM traffic WHERE scope='school' AND radius=250").fetchone()[0]==1
    assert coverage['unmatched_pedestrian_rows']==0
    c.close()

def test_directory_workbook(env):
    from openpyxl import Workbook
    import io
    w=Workbook(); sh=w.active;sh.append(['Publisher note']);sh.append(['DBN','School Name','Grade Span','Zip Code']);sh.append(['01M123','Fixture','K-5','10002']);b=io.BytesIO();w.save(b)
    assert ingest.parse_school(list(ingest.directory_rows(b.getvalue()))[0])[0]=='01M123'

def test_education_missing_and_suppressed(env):
    c=store.init(env/'education.sqlite'); c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',('01M001','Fixture','Manhattan','10002','01','K-5','',None,None,None,None,''))
    f=env/'reviewed.csv';f.write_text('school_id,metric,period,value,status,source_url,notes\n01M001,school_incidents,2024-2025,,suppressed,https://example.org/,Source suppression\n')
    assert ingest.load_education(c,f)==1
    rows=web.education(c,'01M001');assert next(x for x in rows if x['metric']=='school_incidents')['value'] is None
    assert next(x for x in rows if x['metric']=='enrollment')['status']=='not_available'
    c.close()

def test_keyset_count_mismatch(monkeypatch):
    def soda(client,ds,**params): return [{'n':'2'}] if 'count(*)' in params['$select'] else [{'collision_id':'1'}]
    monkeypatch.setattr(ingest,'soda',soda)
    with pytest.raises(ValueError,match='expected 2'): list(ingest.stream(None,'test','1=1','collision_id','collision_id'))
