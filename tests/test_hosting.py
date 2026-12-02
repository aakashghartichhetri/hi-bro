import httpx,pytest,io,json
from pathlib import Path
from fastapi.testclient import TestClient
from ifms import postal_fetch, ingest, app
from scripts.zip_acceptance import audit

def test_download_direct_link():
    def handler(r):
        if r.url.path.endswith('LCGMS.aspx'):return httpx.Response(200,text='<a href="/report.xlsx">Downloadable School Data in Excel Format</a>')
        assert r.url.path=='/report.xlsx';return httpx.Response(200,content=b'fixture')
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:assert postal_fetch.acquire(c,ingest.request)==b'fixture'

def test_download_postback():
    html='''<form method="post" action="LCGMS.aspx"><input type="hidden" name="__VIEWSTATE" value="token"><a href="javascript:__doPostBack('download','')">Downloadable School Data in Excel Format</a></form>'''
    def handler(r):
        if r.method=='GET':return httpx.Response(200,text=html)
        assert b'__VIEWSTATE=token' in r.content and b'__EVENTTARGET=download' in r.content;return httpx.Response(200,content=b'fixture')
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:assert postal_fetch.acquire(c,ingest.request)==b'fixture'

@pytest.mark.parametrize('html',['<html>login</html>','<a href="https://example.org/f.xlsx">Downloadable School Data in Excel Format</a>'])
def test_unsafe_or_unknown_report_rejected(html):
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=html))) as c:
        with pytest.raises(ValueError):postal_fetch.acquire(c,ingest.request)

def test_persistent_override(tmp_path):
    d=tmp_path/'source-data';d.mkdir();p=d/'lcgms.csv';p.write_text('DBN,ZIP\n01M015,10009\n')
    assert postal_fetch.resolve(None,None,tmp_path)==(p,True)
    (d/'lcgms.xlsx').touch()
    with pytest.raises(ValueError):postal_fetch.resolve(None,None,tmp_path)

def test_download_invalid_payload_has_actionable_error(tmp_path):
    def handler(r):
        if r.url.path.endswith('LCGMS.aspx'):return httpx.Response(200,text='<a href="/report.xlsx">Downloadable School Data in Excel Format</a>')
        return httpx.Response(200,content=b'<html>bad</html>')
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        with pytest.raises(ValueError,match='save genuine XLSX'):postal_fetch.resolve(c,ingest.request,tmp_path)

def test_all_demo_zip_acceptance():
    assert ingest.refresh('demo')
    with TestClient(app.app) as c:r=audit(c)
    assert r['passed'] and next(x for x in r['checks'] if x['check']=='every ZIP filter and aggregate export')['zips']==7

def test_real_reference_fixture_zip_filters(tmp_path):
    from ifms import store
    from contextlib import closing
    refs=json.loads((Path(__file__).resolve().parents[1]/'docs/ZIP-REFERENCE.json').read_text())
    with closing(store.init(store.DB)) as db:
        for r in refs:db.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(r['dbn'],'TEST FIXTURE',r['borough'],r['zip'],r['dbn'][:2],'K-5','',None,None,None,None,''))
        store.setmeta(db,mode='demo',release_id='reference-fixture',school_count=len(refs));db.commit()
    with TestClient(app.app) as c:
        for r in refs:
            result=c.get('/api/v1/schools',params={'zip':r['zip'],'borough':r['borough']}).json()
            assert [x['id'] for x in result['items']]==[r['dbn']]

@pytest.mark.parametrize('revision',[False,True])
def test_grouped_publisher_zip_comparison(monkeypatch,revision):
    from ifms import store
    from contextlib import closing
    from scripts import zip_acceptance as za
    # Simulated source grouped results, not publisher data. Independent query
    # normalization includes ZIP+4 and malformed/null postal records.
    assert ingest.refresh('demo')
    with closing(store.connect()) as c:
        for r in json.loads((Path(__file__).resolve().parents[1]/'docs/ZIP-REFERENCE.json').read_text()):
            c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(r['dbn'],'TEST FIXTURE',r['borough'],r['zip'],r['dbn'][:2],'K-5','',None,None,None,None,''))
        m=store.meta(c); years=m['years'];coverage=[];groups={}
        for y in years:
            rows=list(c.execute("SELECT entity,crashes FROM traffic WHERE scope='zip' AND year=?",(y,)))
            groups[y]=[{'zip_code':r[0]+'-1234','n':str(r[1])} for r in rows]
            n=sum(r[1] for r in rows);coverage.append({'year':y,'end_exclusive':f'{y+1}-01-01','crashes':n,'missing_zip_crashes':0,'missing_coordinate_crashes':0})
        store.setmeta(c,mode='live',school_count=20,traffic_coverage=coverage);c.commit()
    def mock_soda(c,dataset,**params):
        y=int(params['$where'].split("'")[1][:4]); rows=[dict(r) for r in groups[y]]
        assert params['$group']=='zip_code'
        if revision:rows[0]['n']=str(int(rows[0]['n'])+1)
        return rows
    monkeypatch.setattr(za,'soda',mock_soda)
    with TestClient(app.app) as c:r=za.audit(c,True,True)
    checks=[x for x in r['checks'] if x['check'].startswith('publisher grouped ZIP counts')]
    assert len(checks)==3 and all(x['passed']==(not revision) for x in checks)

def test_many_zip_filters_and_pagination():
    from ifms import store
    from contextlib import closing
    assert ingest.refresh('demo')
    with closing(store.connect()) as c:
        for i in range(747):
            z=f'{11000+i%125:05d}';c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(f'fixture-{i}',f'Synthetic school {i}','Queens',z,'24','K-5','',None,None,None,None,''))
        store.setmeta(c,school_count=755);c.commit()
    with TestClient(app.app) as c:r=audit(c)
    # The independent catalog grouping verifies pagination and all 132 ZIPs.
    row=next(x for x in r['checks'] if x['check']=='every ZIP filter and aggregate export')
    assert row['passed'] and row['zips']==132
