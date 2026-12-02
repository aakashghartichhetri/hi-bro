import io, json, zipfile
from contextlib import closing
import httpx, pytest, shapefile
from openpyxl import Workbook
from pyproj import CRS
from ifms import ingest, catalog, store, school_points, school_postal

def archive(ids):
    shp,shx,dbf=(io.BytesIO() for _ in range(3))
    with shapefile.Writer(shp=shp,shx=shx,dbf=dbf,shapeType=shapefile.POINT) as w:
        for f in ('ATS','Building_C','Location_C','Name','Geographic','Latitude','Longitude'): w.field(f,'C',32)
        for ident in ids:
            w.point(-73.98,40.71);w.record(ident,ident[2:],ident[2:],'School','01','40.71','-73.98')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for ext,f in [('shp',shp),('shx',shx),('dbf',dbf)]:z.writestr('Schools.'+ext,f.getvalue())
        z.writestr('Schools.prj',CRS.from_epsg(4326).to_wkt())
    return buf.getvalue()

def workbook(path, rows):
    wb=Workbook();ws=wb.active;ws.append(['Official source fixture']);ws.append(['ATS_System_Code','Primary Address Line 1','Zip','Primary Building Code','Status Descriptions','Principal Name']);
    for row in rows: ws.append([*row,'Not included'])
    wb.save(path)

def test_real_reported_schema_ats_automatic():
    geo,report=school_points.convert(archive(['01M001']))
    assert report['dbn_fields']==['ATS','Location_C'] and report['features_with_zip']==0
    assert geo['features'][0]['properties']['building_code']=='M001'

def test_full_simulated_747_school_catalog(tmp_path,monkeypatch):
    ids=[f'01{b}{i:03d}' for b,n in [('M',149),('X',149),('K',149),('Q',150),('R',150)] for i in range(1,n+1)]
    raw=archive(ids[:-2]);postal=tmp_path/'lcgms.xlsx'; zips=dict(M=10002,X=10451,K=11201,Q=11101,R=10301)
    workbook(postal,[(i,'1 Main Street',zips[i[2]],i[2:],'Open') for i in ids]);monkeypatch.setenv('IFMS_SCHOOL_LOCATIONS_FILE',str(postal))
    directory=('dbn,school_name,gradespan\n'+'\n'.join(f'{i},School {i},K-5' for i in ids)).encode()
    monkeypatch.setattr(ingest,'directory_download',lambda c:(directory,'https://example.org/directory.csv','fixture.csv'))
    with closing(store.init(tmp_path/'candidate.sqlite')) as db,httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=raw))) as c:
        n,_=ingest.load_directory(db,c);assert n==747
        assert db.execute('SELECT count(zip), count(lat) FROM schools').fetchone()[:]==(747,745)
        p=json.loads(db.execute("SELECT details FROM provenance WHERE source='school_postal'").fetchone()[0]);assert p['zip_filled']==747 and p['building_matches']==745 and p['building_unconfirmed']==2 and 'Not included' not in json.dumps(p)

def record(): return ('01M001','School','Manhattan',None,'01','K-5','',40.71,-73.98,None,'','')

@pytest.mark.parametrize('rows',[
 [('01M001','1 Main Street',10002,'M002','Open')],
 [('01M001','1 Main Street',10002,'M001','Open'),('01M001','1 Main Street',10003,'M001','Open')],
 [('01M001','1 Main Street',10002,'M001','Open'),('01M001','2 Main Street',10002,'M001','Open')],
])
def test_conflicting_campus_or_postal_withheld(tmp_path,rows):
    postal=tmp_path/'lcgms.xlsx';workbook(postal,rows);geo,_=school_points.convert(archive(['01M001']));records={'01M001':record()}
    p=school_postal.enrich(records,postal,json.dumps(geo));assert records['01M001'][3] is None and p['conflicting_dbns']==['01M001']

def test_csv_exact_dbn_and_open_status(tmp_path):
    p=tmp_path/'postal.csv';p.write_text('ATS SYSTEM CODE,ZIP_CODE,STATUS\n01M001,10002,Open\n01M002,10003,Closed\nM003,10004,Open\n')
    idx,r=school_postal.load(p);assert set(idx)=={'01M001'} and r['rows_skipped']==2

@pytest.mark.parametrize('body',[b'<html>login</html>',b'Location_Code,ZIP\nM001,10002\n',b'DBN,NAME\n01M001,School\n'])
def test_invalid_report_rejected(tmp_path,body):
    p=tmp_path/'postal.csv';p.write_bytes(body)
    with pytest.raises(ValueError):school_postal.load(p)
