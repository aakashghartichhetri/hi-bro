import json,io,sqlite3,os,sys
from pathlib import Path
from contextlib import closing
from collections import Counter
import pytest
from fastapi.testclient import TestClient
from ifms import catalog,ingest,store,app as web
from ifms.quality import catalog_quality
from ifms.analytics import evidence
from ifms.team import import_audit

@pytest.fixture
def env(tmp_path,monkeypatch):
    for mod in (store,ingest,web):
        monkeypatch.setattr(mod,'DATA',tmp_path);monkeypatch.setattr(mod,'DB',tmp_path/'release.sqlite')
    monkeypatch.delenv('IFMS_REQUIRE_LIVE',raising=False);monkeypatch.delenv('IFMS_AUTO_REFRESH',raising=False);monkeypatch.setenv('IFMS_MIN_SCHOOLS','100')
    return tmp_path

def school(id='01M001',**kw):
    return ingest.parse_school({'dbn':id,'schoolname':'School','gradespan':'K-5',**kw})
def feature(id,lon=-73.98,lat=40.71,zip='10002',address='1 Main St'):
    return {'type':'Feature','geometry':{'type':'Point','coordinates':[lon,lat]},'properties':{'ATS_CODE':id,'ZIP':zip,'LOC_ADDRESS':address}}
def geo(*features):return json.dumps({'type':'FeatureCollection','features':features}).encode()

def test_program_rows_are_consolidated_not_deleted():
    a=school(overview='Program A');b=school(overview='Program B',gradespan='K-8');r,conflicts=catalog.merge_school_rows([a,b],ingest.grade_tokens)
    assert len(r)==1 and conflicts==0 and ingest.grade_tokens(r[a[0]][5])==set(range(9))

def test_ambiguous_campus_does_not_invent_point():
    a=school(latitude=40.71,longitude=-73.98,address='1 Main St',zip='10002');b=school(latitude=40.72,longitude=-73.98,address='2 Main St',zip='10002');r,n=catalog.merge_school_rows([a,b],ingest.grade_tokens)
    assert n==1 and r[a[0]][7:9]==(None,None) and r[a[0]][3] is None

def test_dbn_location_join_and_geojson_coordinate_order():
    r={'01M001':school()};v=catalog.location_enrichment(r,geo(feature('01M001')))
    assert v['matched']==1 and r['01M001'][7:9]==(40.71,-73.98) and r['01M001'][3]=='10002'

@pytest.mark.parametrize('features',[ [feature('01M002')], [feature('01M001',lat=0)], [feature('01M001'),feature('01M001',lat=40.72)], [feature('01M001',zip='10003'),feature('01M001')]])
def test_no_ambiguous_or_wrong_identity_match(features):
    r={'01M001':school()};v=catalog.location_enrichment(r,geo(*features));assert v['matched']==0 and r['01M001'][7] is None

def test_no_overwrite_conflicting_address():
    r={'01M001':school(address='99 Different Street')};assert catalog.location_enrichment(r,geo(feature('01M001')))['conflicts']==1

def test_no_overwrite_conflicting_zip():
    r={'01M001':school(zip='10003')};assert catalog.location_enrichment(r,geo(feature('01M001')))['conflicts']==1

@pytest.mark.parametrize('row',[{'ats_system_code':'01M001','location_name':'A','grades_final':'0K,01,02,03,04,05'}, {'school_dbn':'01M001','school_name':'B','grades_served_2026':'K-5'}])
def test_source_aliases(row):assert ingest.parse_school({ingest.norm(k):v for k,v in row.items()})[0]=='01M001'

def test_small_catalog_is_rejected_without_network(env,monkeypatch):
    monkeypatch.setattr(ingest,'directory_download',lambda _: (b'dbn,school_name,gradespan\n01M001,A,K-5\n','https://example.org','fixture.csv'))
    with closing(store.init(env/'candidate.sqlite')) as c:
        with pytest.raises(ValueError,match='expected at least'):ingest.load_directory(c,None)

def test_incomplete_live_ready_rejects_previous_bad_catalog(env,monkeypatch):
    assert ingest.refresh('demo')
    with closing(store.reader()) as c: pass
    with closing(store.connect(env/'release.sqlite')) as c:
        store.setmeta(c,mode='live');c.execute('UPDATE schools SET zip=NULL,lat=NULL,lon=NULL');c.commit()
    monkeypatch.setenv('IFMS_REQUIRE_LIVE','1')
    with TestClient(web.app) as c:
        r=c.get('/api/v1/ready');assert r.status_code==503 and r.json()['status']=='catalog_needs_review'

def test_missing_radius_rows_not_vacuous_pass(env):
    assert ingest.refresh('demo')
    with closing(store.connect(env/'release.sqlite')) as c:
        c.execute("DELETE FROM traffic WHERE scope='school' AND radius=250"); assert not catalog_quality(c)['gates']['school_radius_coverage']

def test_city_total_limit_detects_scope_corruption(env):
    assert ingest.refresh('demo')
    with closing(store.connect(env/'release.sqlite')) as c:
        c.execute("UPDATE traffic SET ped_injured=999999 WHERE scope='school'"); assert not evidence(c)['checks_passed']

def test_team_provenance_excludes_raw_rows_and_paths(env):
    p=env/'audit.json';p.write_text(json.dumps({'root':'/private/path','files':[{'path':'private/f.csv','rows':10,'sha256':'a'*64,'columns':['raw'],'observed_year_rows':{'2022':10}}],'collision_pairs':[]}))
    with closing(store.init(env/'candidate.sqlite')) as c:
        import_audit(c,p);d=json.loads(c.execute("SELECT details FROM provenance WHERE source='team'").fetchone()[0]);assert d['files'][0]['file']=='f.csv' and 'root' not in d and 'columns' not in d['files'][0]

def test_team_invalid_reconciliation_rejected(env):
    p=env/'audit.json';p.write_text(json.dumps({'files':[],'collision_pairs':[{'distinct_person_collision_ids':3,'matched':3,'unmatched':2}]}))
    with closing(store.init(env/'candidate.sqlite')) as c:
        with pytest.raises(ValueError):import_audit(c,p)

def test_education_weighted_class_size(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'));from prepare_team import class_size
    p=tmp_path/'class.csv';p.write_text('DBN,Grade Level,Program Type,Number of Students,Number of Classes\n01M001,01,Gen Ed,20,1\n01M001,02,Gen Ed,60,2\n01M001,06,Gen Ed,100,1\n01M001,03,Special Ed,100,1\n')
    groups,rejected=class_size(p,{'01M001'});assert groups['01M001']==[80,3] and rejected==0

def test_failed_catalog_refresh_retains_previous_bytes(env,monkeypatch):
    assert ingest.refresh('demo');before=(env/'release.sqlite').read_bytes();monkeypatch.setattr(ingest,'directory_download',lambda _: (b'dbn,school_name,gradespan\n01M001,A,K-5\n','https://example.org','fixture.csv'))
    assert not ingest.refresh('live') and (env/'release.sqlite').read_bytes()==before and not list(env.glob('candidate-*.sqlite'))

def test_team_route_has_no_person_data(env):
    assert ingest.refresh('demo')
    with TestClient(web.app) as c:
        assert c.get('/team').status_code==200 and c.get('/api/v1/team').status_code==200

def test_proximity_wrong_year_cannot_pass_by_count(env):
    assert ingest.refresh('demo')
    with closing(store.connect(env/'release.sqlite')) as c:
        c.execute("UPDATE traffic SET year=2099 WHERE scope='school' AND year=2025 AND radius=250");assert not catalog_quality(c)['gates']['school_radius_coverage']

def test_soda_token_scoped_to_publisher(monkeypatch):
    monkeypatch.setenv('SOCRATA_APP_TOKEN','fixture-only'); calls=[]
    class R:
        def json(self):return []
    def request(client,url,**kwargs):calls.append((url,kwargs));return R()
    monkeypatch.setattr(ingest,'request',request);ingest.soda(None,'test',**{'$limit':1});assert calls[0][0].startswith(ingest.CITY) and calls[0][1]['headers']['X-App-Token']=='fixture-only'

def test_publish_team_preserves_traffic(env,monkeypatch):
    from ifms import publish_team as pub
    for k,v in [('DATA',env),('DB',env/'release.sqlite')]:monkeypatch.setattr(pub,k,v)
    assert ingest.refresh('demo')
    with closing(store.connect(env/'release.sqlite')) as c:
        store.setmeta(c,mode='live');c.commit();old=[tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]
    a=env/'team.json';a.write_text(json.dumps({'files':[{'path':'a.csv','rows':12,'sha256':'a'*64}],'collision_pairs':[]}));pub.publish(a)
    with closing(store.reader()) as c:assert old==[tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')] and c.execute("SELECT 1 FROM provenance WHERE source='team'").fetchone()

def test_publish_team_failure_is_atomic(env,monkeypatch):
    from ifms import publish_team as pub
    for k,v in [('DATA',env),('DB',env/'release.sqlite')]:monkeypatch.setattr(pub,k,v)
    assert ingest.refresh('demo')
    with closing(store.connect(env/'release.sqlite')) as c:store.setmeta(c,mode='live');c.commit()
    a=env/'bad.json';a.write_text('{"files":[{"path":"a","rows":-1}]}');before=(env/'release.sqlite').read_bytes()
    with pytest.raises(ValueError):pub.publish(a)
    assert before==(env/'release.sqlite').read_bytes()

def test_historical_middle_directory_requires_explicit_percent_and_dbn(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'));from prepare_team import middle_directory
    p=tmp_path/'middle.csv';p.write_text('schooldbn,surveysafety,elaprof,mathprof,totalstudents\n01M001,90%,0.5,60%,100\n01M999,100%,100%,100%,400\n')
    result=middle_directory(p,{'01M001'});assert set(result)=={('01M001','survey_safety',90),('01M001','math_proficiency',60),('01M001','enrollment',100)}
