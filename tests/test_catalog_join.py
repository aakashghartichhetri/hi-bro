"""Address normalization and integration tests with the actual postal snapshot.
Admissions and point inputs in the large test are controlled fixtures, NOT live.
"""
import csv, io, json
from collections import Counter
from contextlib import closing
from pathlib import Path
import pytest
from ifms import catalog, ingest, school_postal, store
from ifms.address import address_key

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('a,b',[
    ('333 East 4th Street, New York, NY 10009','333 EAST  4 STREET'),
    ('185 1st Ave., Manhattan, NY 10003','185 1 Avenue'),
    ('90-07 101st St, Ozone Park, NY 11416','90-07 101 STREET'),
    ('90 - 07 101st St\nQueens, NY 11416','90-07 101 Street'),
    ('166 Essex Street Brooklyn NY 11201','166 Essex St'),
    ('230 E. 183rd St.','230 EAST 183 STREET'),
    ('800 Van Siclen Ave, Brooklyn, NY','800 VAN SICLEN AVENUE'),
    ('327 Cherry Street, New York, New York 10002, USA','327 CHERRY STREET'),
])
def test_equivalent_addresses(a,b): assert address_key(a)==address_key(b)

@pytest.mark.parametrize('a,b',[
    ('90-07 101 Street','9007 101 Street'),
    ('90-07 101 Street','90-17 101 Street'),
    ('333 East 4 Street','333 West 4 Street'),
    ('333 East 4 Street','333 East 14 Street'),
    ('1 Main Street','2 Main Street'),
    ('1 Main Street','1 Main Avenue'),
    ('1 St Marks Place','1 Marks Place'),
])
def test_distinct_addresses_remain_distinct(a,b): assert address_key(a)!=address_key(b)

def row(address,zip=None):
    return ('01M015','School','Manhattan',zip,'01','K-5',address,40.71,-73.98,None,'','')

def feature(ident='01M015',building='M015',address=''):
    return {'type':'Feature','geometry':{'type':'Point','coordinates':[-73.98,40.71]},'properties':{'dbn':ident,'building_code':building,'address':address}}

def geo(*features):return json.dumps({'type':'FeatureCollection','features':features}).encode()

@pytest.mark.parametrize('address,building,expected',[
    ('333 East 4th Street, New York, NY 10009','M015',True),
    ('Alternate admissions entrance label','M015',True),
    ('333 East 4th Street, New York, NY 10009','',True),
    ('999 Other Avenue','',False),
    ('333 East 4th Street, New York, NY 10009','M016',False),
])
def test_real_postal_identity_precedence(address,building,expected):
    r={'01M015':row(address)}
    report=school_postal.enrich(r,ROOT/'source-data/lcgms.csv',geo(feature(building=building)))
    assert (r['01M015'][3]=='10009')==expected
    if not expected: assert r['01M015'][7] is None and '01M015' in report['rejected_reasons_by_dbn']
    if address.startswith('Alternate'):
        assert r['01M015'][6]=='333 EAST  4 STREET' and report['lcgms_address_preferred_dbns']==['01M015']

def test_explicit_conflicting_zip_is_not_overwritten():
    r={'01M015':row('333 East 4th Street','10008')}
    report=school_postal.enrich(r,ROOT/'source-data/lcgms.csv',geo(feature()))
    assert r['01M015'][3]=='10008' and report['rejected_reasons_by_dbn']['01M015']==['existing_zip_mismatch']

def test_multiple_buildings_are_not_resolved_by_preference():
    r={'01M015':row('333 East 4th Street')}
    report=school_postal.enrich(r,ROOT/'source-data/lcgms.csv',geo(feature(),feature(building='M016')))
    assert r['01M015'][3] is None and r['01M015'][7] is None and 'multiple_point_buildings' in report['rejected_reasons_by_dbn']['01M015']

def test_duplicate_program_address_formatting_not_ambiguous():
    a=row('333 East 4th St, New York, NY 10009');b=row('333 EAST 4 STREET')
    r,n=catalog.merge_school_rows([a,b],ingest.grade_tokens)
    assert n==0 and r['01M015'][6] and r['01M015'][7]==40.71

def test_point_address_formatting_not_conflict():
    r={'01M015':row('333 East 4th St, New York, NY 10009')}
    assert catalog.location_enrichment(r,geo(feature(address='333 EAST 4 STREET')))['matched']==1

def test_747_school_join_real_postal_controlled_other_sources(tmp_path,monkeypatch):
    postal=ROOT/'source-data/lcgms.csv';idx,_=school_postal.load(postal)
    # Real DBNs, ZIPs, primary addresses, and building codes; synthetic grade
    # eligibility and point positions. Do not represent these as live catalog.
    quotas={'M':149,'X':149,'K':211,'Q':150,'R':88};ids=[];counts=Counter()
    for ident in sorted(idx):
        b=ident[2]
        if counts[b]<quotas[b]:ids.append(ident);counts[b]+=1
    assert len(ids)==747
    buf=io.StringIO(newline='');w=csv.writer(buf);w.writerow(['dbn','school_name','gradespan','address']);features=[]
    for n,ident in enumerate(ids):
        z,addr,bld=next(iter(idx[ident]));formatted=f'{addr}, New York, NY {z}'
        # Two different admissions labels are resolved only by exact building.
        w.writerow([ident,'Controlled school fixture','K-5',('Alternate entrance label' if n<2 else formatted)])
        if n>=2 and n%20==0:w.writerow([ident,'Controlled school fixture','K-5',addr])
        if n<743:features.append(feature(ident,bld))
    monkeypatch.setenv('IFMS_SCHOOL_LOCATIONS_FILE',str(postal))
    monkeypatch.setattr(ingest,'directory_download',lambda c:(buf.getvalue().encode(),'https://example.org/fixture','controlled-fixture.csv'))
    monkeypatch.setattr(catalog,'load_points',lambda c,r:(geo(*features),{'fixture':True}))
    with closing(store.init(tmp_path/'candidate.sqlite')) as db:
        n,_=ingest.load_directory(db,None);assert n==747
        assert db.execute('SELECT count(zip),count(lat) FROM schools').fetchone()[:]==(747,743)
        actual={r[0]:r[1] for r in db.execute('SELECT id,zip FROM schools')}
        assert actual=={i:next(iter(idx[i]))[0] for i in ids}
        p=json.loads(db.execute("SELECT details FROM provenance WHERE source='school_postal'").fetchone()[0]);assert p['postal_dbn_matches']==747 and p['reason_counts']['accepted']==747 and p['reason_counts']['lcgms_address_preferred_matching_building']==2

def test_failure_capture_keeps_inputs_and_reasons(tmp_path,monkeypatch):
    from scripts import check_catalog
    import zipfile
    def fail(c,client,*,capture):
        capture('directory-source.csv',b'dbn,schoolname\n01M015,School\n')
        capture('school-points.geojson',geo(feature()))
        capture('catalog-coverage.json',b'{"school_count":747,"zip_count":0,"point_count":743}')
        c.execute('INSERT INTO provenance VALUES (?,?)',('school_postal',json.dumps({'postal_dbn_matches':747,'zip_filled':0,'reason_counts':{'address_mismatch_without_building_confirmation':747}})))
        raise ValueError('Catalog coverage failed')
    monkeypatch.setattr(ingest,'load_directory',fail)
    sentinel=tmp_path/'release.sqlite';sentinel.write_bytes(b'preserve existing database')
    assert check_catalog.run(tmp_path/'catalog-preflight.json')==1
    r=json.loads((tmp_path/'catalog-preflight.json').read_text());assert r['postal_join_summary']['reason_counts']['address_mismatch_without_building_confirmation']==747
    with zipfile.ZipFile(tmp_path/'catalog-join-evidence.zip') as z:
        assert set(z.namelist())=={'directory-source.csv','school-points.geojson','catalog-coverage.json','catalog-preflight.json'}
    assert sentinel.read_bytes()==b'preserve existing database'

def test_address_precedence_does_not_keep_unrelated_coordinates():
    r={'01M015':row('Alternate entrance label')}
    f=feature();f['geometry']['coordinates']=[-73.90,40.80]
    report=school_postal.enrich(r,ROOT/'source-data/lcgms.csv',geo(f))
    assert r['01M015'][3]=='10009' and r['01M015'][7:9]==(None,None)
    assert report['reason_counts']['point_withheld_after_address_preference']==1
