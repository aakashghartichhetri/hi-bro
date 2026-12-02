"""Regression coverage for the publisher's file-based school point resource."""
import io,json,zipfile
from contextlib import closing
from pathlib import Path
import httpx,pytest,shapefile
from pyproj import CRS,Transformer
from ifms import catalog,ingest,store,school_points


def archive(rows, *, epsg=2263, projection=True, field='ATS_System', cpg=None):
    shp,shx,dbf=(io.BytesIO() for _ in range(3))
    with shapefile.Writer(shp=shp,shx=shx,dbf=dbf,shapeType=shapefile.POINT) as w:
        w.field(field,'C',20);w.field('ZIP_CODE','C',10);w.field('Address','C',80);w.field('Principal','C',80)
        tr=Transformer.from_crs(4326,epsg,always_xy=True)
        for ident,lon,lat,z,addr in rows:
            w.point(*tr.transform(lon,lat));w.record(ident,z,addr,'Not for publication')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for ext,f in [('shp',shp),('shx',shx),('dbf',dbf)]:z.writestr('points/Schools.'+ext,f.getvalue())
        if projection:z.writestr('points/Schools.prj',CRS.from_epsg(epsg).to_wkt())
        if cpg:z.writestr('points/Schools.cpg',cpg)
    return buf.getvalue()

ROW=('01M001',-73.98,40.71,'10002','1 Main St')

@pytest.mark.parametrize('epsg',[2263,4326,3857])
def test_projected_source_coordinates_and_privacy(epsg):
    obj,report=school_points.convert(archive([ROW],epsg=epsg))
    feature=obj['features'][0];assert feature['geometry']['coordinates']==pytest.approx([-73.98,40.71],abs=1e-7)
    assert feature['properties']=={'dbn':'01M001','zip':'10002','address':'1 Main St'}
    assert report['distinct_dbns']==1 and 'Principal' in report['fields'] and 'Not for publication' not in json.dumps(obj)

@pytest.mark.parametrize('field',['ATS_System','ATS_CODE','Location_C','DBN','SchoolCode'])
def test_truncated_field_aliases(field):
    assert school_points.convert(archive([ROW],field=field))[1]['distinct_dbns']==1

def test_invalid_and_outside_nyc_rows_omitted():
    obj,report=school_points.convert(archive([ROW,('M001',-73.98,40.71,'10002','x'),('01M002',-80,41,'10003','x')],epsg=4326))
    assert report['skipped_rows']==2 and len(obj['features'])==1

@pytest.mark.parametrize('raw_kind',['missing_projection','unknown_field','not_zip'])
def test_reject_unusable_archive(raw_kind):
    raw=archive([ROW],projection=False) if raw_kind=='missing_projection' else archive([ROW],field='Unknown') if raw_kind=='unknown_field' else b'<html>error</html>'
    with pytest.raises((ValueError,zipfile.BadZipFile)):school_points.convert(raw)

def test_reviewed_field_override():
    obj,report=school_points.convert(archive([ROW],field='Unknown'),dbn_field='Unknown');assert report['dbn_fields']==['Unknown']

def test_cpg_utf8_numeric():
    assert school_points.convert(archive([ROW],cpg='65001'))[1]['distinct_dbns']==1

def test_primary_official_zip_bypasses_failed_legacy_endpoint():
    raw=archive([ROW]);calls=[]
    def handler(req):
        calls.append(str(req.url))
        if str(req.url)==catalog.LEGACY_POINT_URL:return httpx.Response(400)
        assert str(req.url)==catalog.POINT_URL
        return httpx.Response(200,content=raw)
    with httpx.Client(transport=httpx.MockTransport(handler)) as c: geo,detail=catalog.load_points(c,ingest.request)
    assert calls==[catalog.POINT_URL] and detail['source_format']=='shapefile_zip' and '01M001' in catalog.point_index(geo)

@pytest.mark.parametrize('kind',['zip','geojson'])
def test_local_override_no_network(tmp_path,monkeypatch,kind):
    raw=archive([ROW]);obj,_=school_points.convert(raw)
    p=tmp_path/('school.'+kind);p.write_bytes(raw if kind=='zip' else json.dumps(obj).encode())
    monkeypatch.setenv('IFMS_SCHOOL_POINTS_FILE',str(p))
    def forbidden(*args):pytest.fail('Explicit local file must not contact network')
    geo,detail=catalog.load_points(None,forbidden);assert '01M001' in catalog.point_index(geo) and detail['operator_supplied_file']

@pytest.mark.parametrize('body',[b'<html>login</html>',b'{"type":"FeatureCollection","features":[]}',b'PK invalid zip'])
def test_http_200_with_bad_payload_fails_closed(body):
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=body))) as c:
        with pytest.raises(ValueError,match='School point|school point'):catalog.load_points(c,ingest.request)

def test_http_400_actionable_no_legacy_retry():
    calls=[]
    def handler(req):calls.append(str(req.url));return httpx.Response(400)
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        with pytest.raises(ValueError,match='IFMS_SCHOOL_POINTS_FILE'):catalog.load_points(c,ingest.request)
    assert calls==[catalog.POINT_URL]


def fixture_catalog(n=500):
    # 5 boroughs, no coordinates or ZIP in the workbook, program duplicates.
    rows=[];points=[]
    for b,z in [('M','10002'),('X','10451'),('K','11201'),('Q','11101'),('R','10301')]:
        for i in range(1,n//5+1):
            ident=f'01{b}{i:03d}';rows.append(f'{ident},School {ident},K-5');points.append((ident,-73.98,40.71,z,'1 Main St'))
    return ('dbn,school_name,gradespan\n'+'\n'.join(rows+rows[:3])).encode(),archive(points)


def test_full_catalog_from_zip_with_500_schools(tmp_path,monkeypatch):
    directory,raw=fixture_catalog();monkeypatch.setattr(ingest,'directory_download',lambda c:(directory,'https://example.org/directory.csv','fixture.csv'))
    with closing(store.init(tmp_path/'candidate.sqlite')) as db,httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=raw))) as c:
        count,_=ingest.load_directory(db,c);assert count==500
        assert db.execute('SELECT count(*) FROM schools WHERE zip IS NOT NULL AND lat IS NOT NULL').fetchone()[0]==500
        detail=json.loads(db.execute("SELECT details FROM provenance WHERE source='school_points'").fetchone()[0]);assert detail['conversion']['distinct_dbns']==500 and detail['source_format']=='shapefile_zip'


def test_failed_geography_refresh_retains_existing_release(tmp_path,monkeypatch):
    assert ingest.refresh('demo');existing=tmp_path/'release.sqlite';before=existing.read_bytes()
    directory,_=fixture_catalog();monkeypatch.setattr(ingest,'directory_download',lambda c:(directory,'https://example.org/directory.csv','fixture.csv'))
    def request(c,url,**kwargs):raise httpx.HTTPStatusError('400',request=httpx.Request('GET',url),response=httpx.Response(400))
    monkeypatch.setattr(ingest,'request',request)
    assert not ingest.refresh('live') and existing.read_bytes()==before
