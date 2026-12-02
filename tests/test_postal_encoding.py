import codecs
import csv
import io
import pytest
from ifms import school_postal, postal_fetch, ingest
import httpx

@pytest.mark.parametrize('encoding,bom,delimiter', [
    ('utf-16-le', codecs.BOM_UTF16_LE, '\t'),
    ('utf-16-be', codecs.BOM_UTF16_BE, '\t'),
    ('utf-16-le', codecs.BOM_UTF16_LE, ','),
    ('utf-8', codecs.BOM_UTF8, '\t'),
    ('utf-8', b'', ','),
    ('utf-8', b'', ';'),
    ('utf-32-le', codecs.BOM_UTF32_LE, '\t'),
])
def test_delimited_report_even_with_xlsx_extension(tmp_path, encoding, bom, delimiter):
    text=io.StringIO(newline=''); writer=csv.writer(text, delimiter=delimiter)
    writer.writerow(['Official report, generated today'])
    writer.writerow(['ATS_System_Code','ZIP','Primary Address Line 1','Primary Building Code','Status Descriptions'])
    writer.writerow(['01M001','10009','1 Café Street, Floor 2','M001','Open'])
    writer.writerow(['01M002','10010','2 Main Street','M002','Closed'])
    p=tmp_path/'lcgms.xlsx'; p.write_bytes(bom+text.getvalue().encode(encoding))
    idx,report=school_postal.load(p)
    assert dict(idx)=={'01M001': {('10009','1 Café Street, Floor 2','M001')}}
    assert report['rows_skipped']==1

@pytest.mark.parametrize('raw',[b'\xff', b'\xff\xfe\x01', '<html>login</html>'.encode('utf-16'), 'DBN\tName\n01M001\tSchool'.encode('utf-16'), b'\x00\x00\x00'])
def test_bad_encoding_or_missing_headers_rejected(tmp_path,raw):
    p=tmp_path/'lcgms.xlsx';p.write_bytes(raw)
    with pytest.raises(ValueError): school_postal.load(p)

def test_auto_download_utf16_report(tmp_path,monkeypatch):
    raw='ATS\tZIP\n01M001\t10009\n'.encode('utf-16')
    monkeypatch.setattr(postal_fetch,'acquire',lambda *a:raw)
    p,operator=postal_fetch.resolve(None,None,tmp_path)
    try:
        assert not operator
        assert '01M001' in school_postal.load(p)[0]
    finally: p.unlink()
