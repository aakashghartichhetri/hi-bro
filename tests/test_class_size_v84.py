import io
from contextlib import closing
from openpyxl import Workbook
import pytest
from ifms.class_size_source import parse
from ifms import class_size_sync,store,ingest
from test_reconciliation import setup_sources


def workbook(rows, corrupt=False, duplicate=False):
    w=Workbook();a=w.active;a.title='K-5 Average';b=w.create_sheet('K-5 Counts');w.create_sheet('MS HS Average')
    a.append(['DBN','School Name','Grade Level','Program Type','Number of Students','Number of Classes','Average Class Size']);b.append(['DBN','School Name','Grade Level','Program Type','Class Size','Number of Students','Number of Classes'])
    for i,(sid,g,p,n,k) in enumerate(rows):
        a.append([sid,'Fixture',g,p,n,k,n/k]);b.append([sid,'Fixture',g,p,str(n/k),n+(1 if corrupt and i==0 else 0),k])
    if duplicate:b.append(list(b.values)[-1])
    f=io.BytesIO();w.save(f);return f.getvalue()


def test_actual_schema_reconciles_and_uses_observed_grades():
    rows=[('01M001','K','Gen Ed',20,1),('01M001','05','Gen Ed',90,3),('01M002','05','Gen Ed',30,2),('01M003','K','ICT',20,1),('01M003','05','Gen Ed',20,1)]
    records,report=parse(workbook(rows),{'01M001':'5','01M002':'5','01M003':'5'})
    assert {r[0]:r[3] for r in records}=={'01M001':27.5,'01M002':15}
    assert report['reconciliation']['groups']==5 and report['reconciliation']['passed']
    assert report['excluded']['incomplete_grade_coverage']==1
    assert 'grades K,5' in records[0][-1]

@pytest.mark.parametrize('kwargs',[{'corrupt':True},{'duplicate':True}])
def test_rejects_disagreement_and_duplicate_buckets(kwargs):
    rows=[('01M001','05','Gen Ed',20,1),('01M002','05','Gen Ed',30,2)]
    with pytest.raises(ValueError):parse(workbook(rows,**kwargs),{'01M001':'5','01M002':'5'})


def test_local_only_atomic_publisher(monkeypatch,tmp_path):
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with closing(store.reader()) as c:
        ids=[r[0] for r in c.execute('SELECT id FROM schools LIMIT 2')]
        before=[tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]
    rows=[(sid,g,'Gen Ed',22,1) for sid in ids for g in ('K','01','02','03','04','05')]
    p=tmp_path/'class.xlsx';p.write_bytes(workbook(rows));r=class_size_sync.sync(p);assert r['inserted']==2
    with closing(store.reader()) as c:
        assert c.execute("SELECT count(*) FROM education WHERE metric='class_size'").fetchone()[0]==2
        assert before==[tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]
    saved=store.DB.read_bytes();p.write_bytes(workbook(rows,corrupt=True))
    with pytest.raises(ValueError):class_size_sync.sync(p)
    assert store.DB.read_bytes()==saved
