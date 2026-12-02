import csv, io, json
from contextlib import closing
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from ifms import store,ingest,ranking,family,policy,education_sources as sqr,publish_family,cafeteria
from ifms.app import app
from test_reconciliation import setup_sources

@pytest.fixture
def client():
    assert ingest.refresh('demo')
    with TestClient(app) as h:yield h

def test_full_ten_weights_and_group_totals():
    assert len(family.FULL)==10 and sum(family.FULL.values())==100
    assert [sum(v for k,v in family.FULL.items() if family.KEY_GROUP[k]==g) for g in range(5)]==[35,20,20,15,10]
    assert all(sum(w.values())==100 and 'economic_need' not in w for w in ranking.WEIGHTS.values())

@pytest.mark.parametrize('p',['0,0,0,0,0','1,2,3','1,2,3,4,101','1,2,-3,4,5','nan,1,2,3,4','１,2,3,4,5','1,2,3,4,5,6'])
def test_invalid_priorities(client,p):
    assert client.get('/api/v1/schools',params={'sort':'family_match','priorities':p}).status_code==422

def test_default_family_all_ten_and_custom_order(client):
    with closing(store.connect()) as c:
        # Deliberately different rank preferences, not live NYC outcomes.
        c.execute("UPDATE education SET value=CASE school_id WHEN 'D001' THEN 90 ELSE 60 END WHERE metric IN ('ela_proficiency','math_proficiency','growth_ela')")
        c.execute("UPDATE education SET value=CASE school_id WHEN 'D001' THEN 60 ELSE 90 END WHERE metric IN ('teacher_safety','cafeteria_clear')");c.commit()
    def search(p):return client.get('/api/v1/schools',params={'zip':'10002','sort':'family_match','priorities':p}).json()
    a=search('100,0,0,0,0');b=search('0,0,100,0,0')
    assert a['ranking']['mode']==b['ranking']['mode']=='family_full'
    assert a['items'][0]['id']=='D001' and b['items'][0]['id']=='D006'
    assert len(a['items'][0]['ranking']['components'])==10
    assert sum(a['ranking']['weights'].values())==100 and a['ranking']['category_weights']['Learning']==100
    assert all(x['ranking']['score'] is not None for x in a['items'])
    assert client.get('/api/v1/schools?sort=traffic&priorities=1,2,3,4,5').status_code==422

def test_fallback_uses_same_model_for_every_school(client):
    with closing(store.connect()) as c:
        c.execute("DELETE FROM education WHERE metric IN ('growth_ela','cafeteria_clear')");c.commit()
    r=client.get('/api/v1/schools?sort=family_match').json();assert r['ranking']['mode']=='family_essential' and r['ranking']['ranked']==8
    assert all(len(s['ranking']['components'])==8 for s in r['items'])
    with closing(store.connect()) as c:
        c.execute("DELETE FROM education WHERE metric IN ('instruction_support','family_trust','class_size')");c.commit()
    r=client.get('/api/v1/schools?sort=family_match').json();assert r['ranking']['mode']=='school_core' and r['ranking']['ranked']==8
    r=client.get('/api/v1/schools?sort=family_match&priorities=0,0,0,0,100').json();assert r['ranking']['ranked']==0 and r['ranking']['fallback_reason']

def test_full_explicit_missing_does_not_become_zero(client):
    with closing(store.connect()) as c:
        c.execute("DELETE FROM education WHERE school_id='D001' AND metric='cafeteria_clear'");c.commit()
    r=client.get('/api/v1/schools?sort=family_full').json();assert r['ranking']['ranked']==7
    s=r['items'][-1];assert s['id']=='D001' and s['ranking']['score'] is None
    assert next(x for x in s['ranking']['components'] if x['key']=='cafeteria_clear')['value'] is None
    r=client.get('/api/v1/policy').json();assert r['family_models']=={'family_full':7,'family_essential':8,'school_core':8}

def test_new_survey_adapter_exact_labels_only():
    cat=[{'report_type':'EMS','metric_variable_name':'t_inst','metric_display_name':'Instructional Leadership (Teachers)'},{'report_type':'EMS','metric_variable_name':'p_trust','metric_display_name':'Parent-Teacher Trust (Parents)'},{'report_type':'EMS','metric_variable_name':'other','metric_display_name':'Instructional Leadership Score'}]
    rt,selected,_=sqr.choose(cat);assert set(selected)=={'instruction_support','family_trust'}
    rows=[dict(dbn='01M001',report_type='EMS',school_type='Elementary',school_year='2024',report_year='2025',metric_variable_name=v[0],metric_display_name=v[1],metric_value='.81',number_of_students='4' if k=='family_trust' else '30') for k,v in selected.items()]
    data,_=sqr.parse_rows(rows,2025,rt,selected,{'01M001'});d={r[1]:r for r in data};assert d['instruction_support'][3]==81 and d['family_trust'][3] is None

@pytest.mark.parametrize('notes,value',[('growth from test score change',60),('definition=ela_grade3_level2_to_grade5_level34; denominator=5; numerator=3',60),('definition=ela_grade3_level2_to_grade5_level34; denominator=20; numerator=10',60)])
def test_growth_requires_comparable_denominator(notes,value):
    with pytest.raises(ValueError):family.reviewed_record('growth_ela',value,'available','https://tools.nycenet.edu/snapshot/',notes)

def test_cafe_dedup_and_unknown_facility(tmp_path):
    raw=tmp_path/'raw.csv';walk=tmp_path/'walk.csv';raw.write_text('Record ID,InspectionDate,Code,Level\nA,2024-09-01,01,Critical\nA,2024-09-01,01,Critical\nA,2024-09-01,02,General\nA,2025-03-02,,\nB,2024-10-02,01,Unknown\nB,2025-03-02,,\nC,2025-03-02,,\n')
    walk.write_text('school_id,record_id,review_status,source_url,notes\n01M001,A,verified_complete,https://data.cityofnewyork.us/d/5ery-qagt,reviewed campus\n01M002,B,verified_complete,https://data.cityofnewyork.us/d/5ery-qagt,reviewed campus\n01M003,C,verified_complete,https://data.cityofnewyork.us/d/5ery-qagt,reviewed campus\n')
    rows,r=cafeteria.prepare(raw,walk,2025,{'01M001','01M002','01M003'});assert len(rows)==1 and rows[0]['value']==50 and 'visits=2' in rows[0]['notes'];assert r['excluded']=={'unknown_or_unobserved_facility':1,'fewer_than_two_visits':1}
    walk.write_text(walk.read_text().replace('verified_complete','guess'))
    with pytest.raises(ValueError):cafeteria.prepare(raw,walk,2025,{'01M001','01M002','01M003'})

def test_reviewed_publication_atomic_and_retained(monkeypatch,tmp_path):
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with closing(store.reader()) as c:sid=c.execute('SELECT id FROM schools ORDER BY id').fetchone()[0];before=[tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]
    p=tmp_path/'review.csv';notes='definition=ela_grade3_level2_to_grade5_level34; denominator=20; numerator=12'
    p.write_text('school_id,metric,period,value,status,source_url,notes\n'+f'{sid},growth_ela,2024-2025,60,available,https://tools.nycenet.edu/snapshot/,"{notes}"\n')
    assert publish_family.publish(p)['records']==1
    with closing(store.reader()) as c:assert [tuple(r) for r in c.execute('SELECT * FROM traffic ORDER BY scope,entity,year,radius')]==before
    saved=store.DB.read_bytes();p.write_text(p.read_text().replace(',60,',',99,'))
    with pytest.raises(ValueError):publish_family.publish(p)
    assert store.DB.read_bytes()==saved
    setup_sources(monkeypatch,{});assert ingest.refresh('live',years_back=4)
    with closing(store.reader()) as c:assert c.execute("SELECT value FROM education WHERE metric='growth_ela'").fetchone()[0]==60

@pytest.mark.parametrize('mode',['family_full','family_essential','school_core','school_evidence','wellbeing','family_trust','instruction','growth'])
def test_models_http_and_pagination(client,mode):
    r=client.get('/api/v1/schools',params={'sort':mode,'limit':100}).json();assert r['ranking']['ranked']==8
    q=client.get('/api/v1/schools',params={'sort':mode,'limit':2,'page':2}).json();assert q['items']==r['items'][2:4]
    for s in r['items']:
        t=s['ranking'];assert abs(t['score']-sum(x['weight']*x['percentile']/100 for x in t['components']))<.012

def test_program_fit_unknown_is_not_no_or_penalty(client):
    with closing(store.connect()) as c:
        c.execute("UPDATE education SET value=1 WHERE metric='fit_stem' AND school_id='D001'");c.execute("DELETE FROM education WHERE metric='fit_stem' AND school_id='D006'");c.commit()
    a=client.get('/api/v1/schools?zip=10002&sort=family_match').json();assert a['total']==2
    unknown=next(x for x in a['items'] if x['id']=='D006');assert next(x for x in unknown['fit'] if x['key']=='fit_stem')['value'] is None
    assert all('fit_stem' not in x['ranking']['components'] for x in a['items'])
    b=client.get('/api/v1/schools?zip=10002&sort=family_match&fit=fit_stem').json();assert b['total']==1 and b['items'][0]['id']=='D001' and b['fit_filter']['unknown_or_not_confirmed_excluded']==1
    assert b['items'][0]['ranking']['score'] is None
    assert client.get('/api/v1/schools?fit=unknown').status_code==422

def test_incident_rate_requires_denominator():
    notes='definition=reported_incidents_per_100_enrolled; enrollment=400; incidents=6'
    family.reviewed_record('incident_rate',1.5,'available','https://www.nysed.gov/student-support-services/school-safety-and-educational-climate-ssec-incident-data',notes)
    with pytest.raises(ValueError):family.reviewed_record('incident_rate',3,'available','https://www.nysed.gov/',notes)

def test_priorities_no_evidence_no_score(client):
    with closing(store.connect()) as c:c.execute('DELETE FROM education');c.commit()
    r=client.get('/api/v1/schools?sort=family_match&priorities=100,0,0,0,0').json();assert r['ranking']['mode']=='traffic' and r['ranking']['ranked']==0 and sum(r['ranking']['weights'].values())==0
