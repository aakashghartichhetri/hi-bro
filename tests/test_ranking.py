from contextlib import closing
import pytest
from fastapi.testclient import TestClient
from ifms import store, ingest, app as web
from ifms.ranking import midranks, academic_period, complete_traffic_years

@pytest.fixture
def ranked_client():
    assert ingest.refresh('demo')
    with TestClient(web.app) as c: yield c

def test_midrank_direction_and_ties():
    assert midranks({'a':1,'b':2,'c':2,'d':4},True)=={'a':12.5,'b':50,'c':50,'d':87.5}
    assert midranks({'a':1,'b':2,'c':2,'d':4},False)=={'a':87.5,'b':50,'c':50,'d':12.5}

@pytest.mark.parametrize('value,expected',[('2024-25','2024–2025'),('2024–2025','2024–2025'),('2024/2025','2024–2025'),('2024','None'),('2024-2026','None'),('Fall 2024','None')])
def test_period(value,expected):
    assert str(academic_period(value))==expected

def test_excludes_partial_calendar_period():
    m={'mode':'live','years':[2022,2023,2024,2025,2026],'traffic_coverage':[{'year':y,'end_exclusive':f'{y+1}-01-01' if y<2026 else '2026-12-01'} for y in range(2022,2027)]}
    assert complete_traffic_years(m)==[2023,2024,2025]

def test_auto_rank_before_pagination(ranked_client):
    c=ranked_client; r=c.get('/api/v1/schools?sort=auto&limit=100').json(); assert r['ranking']['mode']=='balanced' and r['ranking']['ranked']==8
    scores=[x['ranking']['score'] for x in r['items']]; assert scores==sorted(scores,reverse=True)
    assert c.get('/api/v1/schools?sort=auto&limit=2&page=2').json()['items']==r['items'][2:4]
    assert all(sum(m['weight'] for m in x['ranking']['components'])==100 for x in r['items'])

def test_zip_grade_filter_rank_and_missing_education(ranked_client):
    c=ranked_client
    with closing(store.connect()) as db:
        db.execute("DELETE FROM education WHERE school_id='D001'");db.commit()
    r=c.get('/api/v1/schools?q=10002&grade=5&sort=auto').json()
    assert r['total']==2 and r['ranking']['mode']=='traffic' and r['ranking']['fallback_reason']
    assert {x['id'] for x in r['items']}=={'D001','D006'}
    assert r['items'][0]['ranking']['traffic_context']['ped_crashes']<=r['items'][1]['ranking']['traffic_context']['ped_crashes']
    assert all(len(x['ranking']['components'])==1 for x in r['items'])
    r=c.get('/api/v1/schools?zip=10002&sort=balanced').json()
    assert r['ranking']['ranked']==0 and all(x['ranking']['score'] is None for x in r['items'])

def test_missing_traffic_is_not_zero(ranked_client):
    c=ranked_client
    with closing(store.connect()) as db:
        db.execute("DELETE FROM traffic WHERE scope='school' AND entity='D001' AND radius=500 AND year=2025");db.commit()
    r=c.get('/api/v1/schools?sort=traffic').json()
    assert r['ranking']['ranked']==7 and r['items'][-1]['id']=='D001'
    assert r['items'][-1]['ranking']['score'] is None and r['items'][-1]['ranking']['components'][0]['value'] is None

def test_single_and_empty_cohorts(ranked_client):
    c=ranked_client; r=c.get('/api/v1/schools?q=D001&sort=auto').json()
    assert r['ranking']['ranked']==0 and r['items'][0]['ranking']['score'] is None
    r=c.get('/api/v1/schools?zip=00000&sort=auto').json();assert r['total']==0 and r['items']==[]
    assert c.get('/api/v1/schools?sort=invalid').status_code==422

def test_auto_uses_common_older_period(ranked_client):
    c=ranked_client
    with closing(store.connect()) as db:
        db.execute("INSERT INTO education SELECT school_id,metric,'2025–2026',value,status,source_url,notes FROM education WHERE school_id IN ('D001','D002')");db.commit()
    r=c.get('/api/v1/schools?sort=auto').json()
    assert r['ranking']['mode']=='balanced' and r['ranking']['education_period']=='2024–2025'

def test_preference_learning_ties_and_missing(ranked_client):
    c=ranked_client
    with closing(store.connect()) as db:
        db.execute("UPDATE education SET value=80 WHERE metric IN ('ela_proficiency','math_proficiency')")
        db.execute("UPDATE education SET status='suppressed',value=NULL WHERE school_id='D001' AND metric='math_proficiency'");db.commit()
    r=c.get('/api/v1/schools?sort=learning').json()
    assert r['ranking']['ranked']==7
    assert all(x['ranking']['rank']==1 and x['ranking']['score']==50 for x in r['items'][:-1])
    assert r['items'][-1]['id']=='D001' and r['items'][-1]['ranking']['rank'] is None

def test_11374_controlled_four_school_order(ranked_client):
    """Screenshot DBNs with deliberately artificial counts; not live scores."""
    ids=['28Q139','28Q174','28Q175','28Q206']; counts=[20,5,10,5]
    with closing(store.connect()) as db:
        for sid,n in zip(ids,counts):
            db.execute('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(sid,sid,'Queens','11374','28','K–5','Controlled fixture',40.73,-73.86,None,None,None))
            for y in [2023,2024,2025]:db.execute('INSERT INTO traffic VALUES (?,?,?,?,?,?,?,?,?,?)',('school',sid,y,500,100,n,0,0,0,0))
        db.commit()
    r=ranked_client.get('/api/v1/schools?q=11374&grade=5&sort=auto').json()
    assert r['ranking']['mode']=='traffic'
    assert [x['id'] for x in r['items']]==['28Q174','28Q206','28Q175','28Q139']
    assert [x['ranking']['rank'] for x in r['items']]==[1,1,3,4]
    assert [x['ranking']['score'] for x in r['items']]==[75,75,37.5,12.5]
