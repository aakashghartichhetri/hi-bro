"""Final audit: direct data requests must never bypass live readiness."""
from contextlib import closing
import subprocess,sys,os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from ifms import app, store, ingest
from test_reconciliation import setup_sources

PUBLIC_DATA=['/api/v1/schools','/api/v1/schools/01M001','/api/v1/overview','/api/v1/map/schools','/api/v1/map/evidence','/api/v1/compare?ids=01M001,01M002','/api/v1/areas/10002/metrics','/api/v1/research','/api/v1/policy','/api/v1/issues/traffic','/api/v1/policy.csv','/api/v1/team','/api/v1/evidence','/api/v1/evidence.csv?year=2025','/api/v1/schools/01M001/passport','/api/v1/schools/01M001/history','/api/v1/history','/api/v1/decision?ids=01M001,01M002','/api/v1/decision.csv?ids=01M001,01M002']

@pytest.mark.parametrize('defect,reason', [('directory','waiting_for_traffic'),('catalog','catalog_needs_review'),('manifest','source_manifests_need_review'),('aggregate','aggregate_needs_review'),('policy','traffic_needs_review')])
def test_failed_live_snapshot_blocks_all_public_data(monkeypatch,defect,reason):
    setup_sources(monkeypatch,{})
    assert ingest.refresh('live',years_back=4)
    monkeypatch.setenv('IFMS_REQUIRE_LIVE','1')
    with TestClient(app.app) as client:
        assert client.get('/api/v1/ready').status_code==200
        assert client.get('/api/v1/schools').status_code==200
        assert client.get('/api/v1/schools').headers['x-ifms-cache']=='HIT'
        with closing(store.connect()) as c:
            m=store.meta(c)
            if defect=='directory':store.setmeta(c,traffic_available=False)
            elif defect=='catalog':c.execute('UPDATE schools SET zip=NULL')
            elif defect=='manifest':
                m['traffic_coverage'][0]['crash_projection_sha256']='!'*64;store.setmeta(c,traffic_coverage=m['traffic_coverage'])
            elif defect=='aggregate':c.execute("UPDATE traffic SET ped_crashes=crashes+1 WHERE scope='city'")
            elif defect=='policy':store.setmeta(c,reconciliation_policy='invalid')
            c.commit()
        r=client.get('/api/v1/ready');assert r.status_code==503 and r.json()['status']==reason
        for url in PUBLIC_DATA:assert client.get(url).status_code==503,url
        assert client.get('/api/v1/status').json()['release'] is None
        assert all(x['details']['state']=='not_loaded' for x in client.get('/api/v1/sources').json()['items'])
        assert client.get('/api/v1/health').status_code==200

def test_gate_recovers_after_atomic_replacement(monkeypatch,tmp_path):
    from shutil import copyfile
    setup_sources(monkeypatch,{})
    assert ingest.refresh('live',years_back=4)
    good=tmp_path/'good.sqlite';copyfile(store.DB,good)
    monkeypatch.setenv('IFMS_REQUIRE_LIVE','1')
    with TestClient(app.app) as client:
        assert client.get('/api/v1/ready').status_code==200
        with closing(store.connect()) as c:store.setmeta(c,traffic_available=False);c.commit()
        assert client.get('/api/v1/schools').status_code==503
        os.replace(good,store.DB)
        assert client.get('/api/v1/ready').status_code==200
        assert client.get('/api/v1/schools').status_code==200

def test_map_excludes_invalid_coordinate_pairs():
    assert ingest.refresh('demo')
    with closing(store.connect()) as c:c.execute("UPDATE schools SET lat=0,lon=0 WHERE id='D001'");c.commit()
    with TestClient(app.app) as client:
        points=client.get('/api/v1/map/schools').json()['items']
        assert len(points)==7 and all(x['id']!='D001' for x in points)
        assert client.get('/api/v1/overview').json()['mapped']==len(points)

def test_existing_only_does_not_download(tmp_path,monkeypatch):
    from scripts import launch
    calls=[];monkeypatch.setattr(launch,'command',lambda *args:calls.append(args) or 0)
    assert launch.main(['live','--existing-only','--data-dir',str(tmp_path)])==1
    assert not calls
    assert not (tmp_path/'release.sqlite').exists()

def test_corrupt_file_fails_closed(monkeypatch):
    store.DB.write_bytes(b'not a sqlite database')
    monkeypatch.setenv('IFMS_REQUIRE_LIVE','1')
    with TestClient(app.app) as client:
        assert client.get('/api/v1/ready').status_code==503
        assert client.get('/api/v1/schools').status_code==503
        assert client.get('/api/v1/status').json()['release'] is None

@pytest.mark.parametrize('script',['browser_check','browser_components','decision_acceptance','education_acceptance','ranking_acceptance','zip_acceptance','smoke','production_acceptance','run_acceptance'])
def test_acceptance_cannot_disable_assertions(script):
    root=Path(__file__).resolve().parents[1]
    r=subprocess.run([sys.executable,'-O',str(root/'scripts'/f'{script}.py'),'--help'],capture_output=True,text=True)
    assert r.returncode!=0 and 'require Python assertions' in r.stderr

@pytest.mark.parametrize('args,education_result,ranking_id,expected', [([],1,'live-fixture',1),(['--traffic-only'],1,'live-fixture',0),(['--traffic-only'],1,'different',1),([],0,'live-fixture',0)])
def test_production_acceptance_scope_and_release(monkeypatch,tmp_path,args,education_result,ranking_id,expected):
    import json
    from types import SimpleNamespace
    from scripts import production_acceptance as prod
    rid='live-fixture'
    e={'release':{'release_id':rid,'mode':'live'},'checks_passed':True,'catalog_quality':{'gates':{'test':True}},'aggregate_sha256':'a'*64}
    class Response:
        def __init__(self,data):self.data=data
        def raise_for_status(self):pass
        def json(self):return self.data
    class Client:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,path):
            if path.endswith('/ready'):return Response({'mode':'live','live_only':True,'auto_refresh':False})
            if path.endswith('/evidence'):return Response(e)
            if '/schools?' in path:return Response({'ranking':{'mode':'core','ranked':4,'total':4,'weights':{'ela':25,'math':25,'attendance':25,'traffic':25}}})
            raise AssertionError(path)
    monkeypatch.setattr(prod,'httpx',SimpleNamespace(Client=lambda **kw:Client()))
    monkeypatch.setattr(prod,'policy_ok',lambda m:True)
    monkeypatch.setattr(prod,'cross_check',lambda e:[{'passed':True}])
    monkeypatch.setattr(prod,'injury_cross_check',lambda e:[{'passed':True}])
    calls=[]
    def run(cmd,**kw):
        script=Path(cmd[1]).name;calls.append(script)
        if '--output' in cmd:
            output=Path(cmd[cmd.index('--output')+1]);output.write_text(json.dumps({'passed':True,'release_id':ranking_id if script=='ranking_acceptance.py' else rid,'publisher_checked':True}))
        return SimpleNamespace(returncode=education_result if script=='education_acceptance.py' else 0)
    monkeypatch.setattr(prod,'subprocess',SimpleNamespace(run=run))
    monkeypatch.setattr(sys,'argv',['production_acceptance.py','--output-dir',str(tmp_path/'evidence'),*args])
    assert prod.main()==expected
    report=json.loads((tmp_path/'evidence'/'production-acceptance.json').read_text())
    assert report['passed']==(expected==0)
    assert ('education_acceptance.py' in calls)==('--traffic-only' not in args)
    assert report['scope']==('traffic_context_pilot' if args else 'education_family_pilot')

def test_ready_reports_production_protection(monkeypatch):
    setup_sources(monkeypatch,{})
    assert ingest.refresh('live',years_back=4)
    with TestClient(app.app) as client:
        assert client.get('/api/v1/ready').json()['live_only'] is False
        monkeypatch.setenv('IFMS_REQUIRE_LIVE','1')
        r=client.get('/api/v1/ready').json()
        assert r['status']=='ready' and r['live_only'] is True and r['auto_refresh'] is False
