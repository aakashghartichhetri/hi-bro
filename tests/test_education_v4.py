import csv,json,io
from contextlib import closing
import httpx,pytest,numpy as np
from ifms import store,ingest,education_sources as src,education_sync as sync,policy,ranking
from ifms.class_size_source import parse
from ifms.analytics import evidence
from test_reconciliation import setup_sources
from fastapi.testclient import TestClient
from ifms.app import app

DEFS={'ela_proficiency':('ela_fixture','ELA Percent Proficient'),'math_proficiency':('math_fixture','Math Percent Proficient'),'attendance_rate':('attendance_k8_all','Average Student Attendance (EMS)'),'teacher_safety':('teacher_fixture','Safety (Teachers)'),'economic_need':('eni_fixture','Economic Need Index')}
def catalogue():return [{'report_type':'EMS','metric_variable_name':v[0],'metric_display_name':v[1]} for v in DEFS.values()]
def rows(ids):
    return [dict(dbn=sid,school_year='2024',report_year='2025',report_type='EMS',school_type='Elementary',metric_variable_name=code,metric_display_name=label,metric_value=str(.55+(i%10)*.03),number_of_students='40') for i,sid in enumerate(sorted(ids)) for code,label in DEFS.values()]
def file_for(tmp_path,ids):
    p=tmp_path/'official-fixture.csv'
    with p.open('w') as f:w=csv.DictWriter(f,fieldnames=src.COLS);w.writeheader();w.writerows(rows(ids))
    return p

def test_exact_labels_and_ambiguity():
    rt,s,a=src.choose(catalogue());assert rt=='EMS' and s==DEFS
    r=catalogue()+[{'report_type':'EMS','metric_variable_name':'wrong','metric_display_name':'ELA Percent Proficient'}]
    _,s,a=src.choose(r);assert 'ela_proficiency' not in s and 'ela_proficiency' in a
    assert src.choose(r,{'ela_proficiency':{'code':'ela_fixture','label':'ELA Percent Proficient'}})[1]==DEFS
    with pytest.raises(ValueError):src.choose(r,{'ela_proficiency':{'code':'fake','label':'fake'}})

@pytest.mark.parametrize('bad',[-.1,1.01,'NaN','inf','72%'])
def test_reject_bad_units(bad):
    r=rows({'01M001'});r[0]['metric_value']=bad
    with pytest.raises(ValueError):src.parse_rows(r,2025,'EMS',DEFS,{'01M001'})

def test_missing_suppressed_and_unknown_denominator():
    r=rows({'01M001'});r[0]['metric_value']='Suppressed';r[1]['number_of_students']='14';r[2]['number_of_students']='';r[4]['metric_value']='.99'
    x,rep=src.parse_rows(r,2025,'EMS',DEFS,{'01M001'});x={q[1]:q for q in x}
    assert x['ela_proficiency'][3] is None and x['math_proficiency'][3] is None and x['economic_need'][3] is None
    assert x['attendance_rate'][3]==55 and 'No usable denominator' in x['attendance_rate'][-1] and rep['core_complete_schools']==0

@pytest.mark.parametrize('kind',['duplicate','year'])
def test_wrong_year_duplicate(kind):
    r=rows({'01M001'});r.append(dict(r[0])) if kind=='duplicate' else r[0].update(school_year='2023')
    with pytest.raises(ValueError):src.parse_rows(r,2025,'EMS',DEFS,{'01M001'})

@pytest.mark.parametrize('kind',['count','scope'])
def test_api_response_validation(kind):
    r=rows({'01M001'})[0]
    def handler(req):
        if req.url.params['$select']=='count(*) as n':return httpx.Response(200,json=[{'n':'2' if kind=='count' else '1'}])
        return httpx.Response(200,json=[dict(r,report_type='HS') if kind=='scope' else r])
    with httpx.Client(transport=httpx.MockTransport(handler)) as h:
        with pytest.raises(ValueError):src.fetch_rows(h,2025,'EMS',{'ela_proficiency':DEFS['ela_proficiency']})

def test_class_size_weighted_and_missing_grades():
    raw=b'DBN,Grade,Program Type,Number of Students,Number of Classes\n01M001,K,Gen Ed,20,1\n01M001,1,Gen Ed,70,3\n01M002,K,General Education,40,2\n01M003,K,Gen Ed,20,1\n'
    x,r=parse(raw,{'01M001':'K,1','01M002':'K','01M003':'K,1'});assert {v[0]:v[3] for v in x}=={'01M001':22.5,'01M002':20};assert r['excluded']['incomplete_grade_coverage']==1
    with pytest.raises(ValueError):parse(raw+b'01M001,K,Gen Ed,20,1\n',{'01M001':'K','01M002':'K'})

def test_education_atomic_and_traffic_retained(monkeypatch,tmp_path):
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with closing(store.reader()) as c:ids={r[0] for r in c.execute('SELECT id FROM schools')};before=[tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]
    p=file_for(tmp_path,ids);rep=sync.sync(local=p);assert rep['core_complete_schools']==105
    with closing(store.reader()) as c:
        assert [tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]==before
        assert evidence(c)['checks_passed'];assert c.execute('SELECT count(*) FROM education').fetchone()[0]==525
    saved=store.DB.read_bytes();p.write_text('not a valid report')
    with pytest.raises(ValueError):sync.sync(local=p)
    assert store.DB.read_bytes()==saved
    # Actual traffic refresh retains source-owned education for unchanged DBNs.
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with closing(store.reader()) as c:assert c.execute('SELECT count(*) FROM education').fetchone()[0]==525
    with TestClient(app) as h:
        r=h.get('/api/v1/schools',params={'zip':'10002','sort':'core','limit':100}).json();assert r['ranking']['ranked']==105
        assert len(r['items'][0]['ranking']['components'])==4
        assert r['items'][0]['ranking']['weight_sensitivity']['scenarios']==6
        assert h.get('/api/v1/policy').json()['education_core_complete']==105
        assert h.get('/api/v1/policy',params={'period':'2000–2001'}).status_code==422
        assert len(list(csv.DictReader(io.StringIO(h.get('/api/v1/policy.csv').text))))==105*len(policy.POLICY_KEYS)

def test_team_weight_structure():
    w=ranking.WEIGHTS['whole_child'];assert sum(w[k] for k in ['ela_proficiency','math_proficiency','class_size'])==50;assert w['teacher_safety']+w['attendance_rate']==25;assert w['traffic']==25
    assert 'economic_need' not in w

def test_econometric_known_coefficients():
    rng=np.random.default_rng(17);schools={};vals={};period='2024–2025'
    for i in range(100):
        sid=str(i);b=['Queens','Brooklyn'][i%2];schools[sid]={'borough':b};a=float(rng.uniform(80,98));e=float(rng.uniform(10,90));y=5+6*a/10-2*e/10+(b=='Queens')*4+float(rng.normal(0,.2))
        for k,v in [('ela_proficiency',y),('attendance_rate',a),('economic_need',e)]:vals[sid,k,period]={'value':v,'source_url':src.SOURCE}
    r=policy.regression(schools,vals,period);assert r['available'];assert r['terms'][0]['estimate']==pytest.approx(6,abs=.15);assert r['terms'][1]['estimate']==pytest.approx(-2,abs=.1)
    for i in schools:vals[i,'attendance_rate',period]['value']=90
    assert not policy.regression(schools,vals,period)['available'];assert not policy.regression({},vals,period)['available']

def test_independent_sqr_value_comparison():
    data,_=src.parse_rows(rows({'01M001','01M002'}),2025,'EMS',DEFS,{'01M001','01M002'})
    export=[dict(school_id=r[0],metric=r[1],value=str(r[3]),status=r[4],source_url=r[5]) for r in data]
    assert src.compare_publication(export,data)['passed']
    export[0]['value']='91.3';r=src.compare_publication(export,data);assert not r['passed'] and r['mismatch_count']==1
