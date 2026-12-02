from pathlib import Path
from collections import defaultdict
from contextlib import closing
import json
import pytest
from fastapi.testclient import TestClient
from ifms import school_postal, store, app, postal_fetch
ROOT=Path(__file__).resolve().parents[1]
SNAP=ROOT/'source-data/lcgms.csv'

def test_actual_snapshot_and_all_zip_filters():
    idx,report=school_postal.load(SNAP)
    assert len(idx)==1901 and all(len(v)==1 for v in idx.values())
    assert report['derived_snapshot']['source_rows']==1904
    byzip=defaultdict(set)
    with closing(store.init(store.DB)) as c:
        for dbn,vals in idx.items():
            z,addr,b=next(iter(vals));byzip[z].add(dbn)
            # Postal-only fixture, NOT a real elementary roster or a live release.
            c.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(dbn,'POSTAL TEST RECORD',store.BOROUGHS[dbn[2]],z,dbn[:2],'',addr,None,None,None,None,''))
        store.setmeta(c,mode='demo',release_id='postal-test-only',school_count=len(idx));c.commit()
    assert len(byzip)==174
    with TestClient(app.app) as client:
        for z,ids in byzip.items():
            actual=set();page=1
            while True:
                r=client.get('/api/v1/schools',params={'zip':z,'limit':100,'page':page});assert r.status_code==200
                data=r.json();assert data['total']==len(ids)
                assert all(row['zip']==z for row in data['items'])
                actual.update(row['id'] for row in data['items'])
                if len(actual)==len(ids):break
                assert data['items'];page+=1
            assert actual==ids
        for ref in json.loads((ROOT/'docs/ZIP-REFERENCE.json').read_text()):
            assert ref['dbn'] in byzip[ref['zip']]

def test_html_export_with_implicit_row_closures(tmp_path):
    raw="<style>.book {color:red}</style><table><tr><TD>ATS System Code</td><TD>Zip</td><TD>Primary Address</td><TD>Building Code</td><TD>Status Description</td></TR><TR><TD>01M015 </td><TD>10009</td><TD>1 A &amp; B Street</td><TD>M015</td><TD>Open</td><TR><TD>01M016</td><TD>10002</td><TD>2 Main Street</td><TD>M016</td><TD>Closed</td></table>"
    p=tmp_path/'lcgms.xlsx';p.write_bytes(raw.encode('utf-16'))
    idx,r=school_postal.load(p);assert dict(idx)=={'01M015':{('10009','1 A & B Street','M015')}} and r['rows_skipped']==1

@pytest.mark.parametrize('markup', ['<table><tr><td>DBN</td><td>ZIP</td><tr><td>01M015</td></table>','<table><tr><td>DBN</td><td>ZIP</td>','<table><tr><td colspan="2">DBN</td><td>ZIP</td></table>','<table><table></table></table>'])
def test_bad_html_export_rejected(tmp_path,markup):
    p=tmp_path/'lcgms.xlsx';p.write_bytes(markup.encode('utf-16'))
    with pytest.raises(ValueError):school_postal.load(p)

def test_snapshot_manifest_mismatch(tmp_path):
    p=tmp_path/'lcgms.csv';p.write_text('DBN,ZIP\n01M015,10009\n');p.with_suffix('.provenance.json').write_text('{}')
    with pytest.raises(ValueError,match='provenance mismatch'):school_postal.load(p)

def test_auto_download_real_html_shape(tmp_path,monkeypatch):
    raw='<table><tr><td>ATS System Code</td><td>ZIP</td><tr><td>01M015</td><td>10009</td></table>'.encode('utf-16')
    monkeypatch.setattr(postal_fetch,'acquire',lambda *a:raw)
    p,operator=postal_fetch.resolve(None,None,tmp_path)
    try:assert not operator and '01M015' in school_postal.load(p)[0]
    finally:p.unlink()

def test_bundled_snapshot_and_operator_precedence(tmp_path,monkeypatch):
    monkeypatch.setenv('IFMS_BUNDLED_POSTAL_FILE',str(SNAP))
    assert postal_fetch.resolve(None,None,tmp_path)==(SNAP,True)
    d=tmp_path/'source-data';d.mkdir();p=d/'lcgms.xlsx';p.write_bytes(b'operator')
    assert postal_fetch.resolve(None,None,tmp_path)==(p,True)
