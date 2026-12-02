"""Focus edition: release-aware descriptive issues and transparent matrix inputs."""
from contextlib import closing
import re
import pytest
from fastapi.testclient import TestClient
from ifms import store, app as web, ingest
from test_app import client, env

@pytest.mark.parametrize('metric',['ped_crashes','ped_injured','child_injured'])
def test_issues_matches_independent_sql(client,metric):
    r=client.get('/api/v1/issues/traffic',params={'year':2023,'metric':metric}).json()
    with closing(store.connect()) as c:
        rows=[dict(x) for x in c.execute('SELECT * FROM traffic WHERE scope=? AND year=? AND radius=0',('zip',2023))]
    rows=sorted(rows,key=lambda x:(-x[metric],x['entity']))
    assert r['year']==2023 and r['metric']==metric and r['zip_count']==len(rows)
    assert [(x['entity'],x[metric]) for x in r['items']]==[(x['entity'],x[metric]) for x in rows[:12]]
    assert r['release_id']==client.get('/api/v1/policy').json()['release_id']
    assert 'not a safety ranking' in r['note']
    assert r['source_url'].endswith('/h9gi-nx95') and r['person_source_url'].endswith('/f55k-p6yu')

@pytest.mark.parametrize('q',['year=2099','metric=crashes','metric=ped_crashes%3BDROP%20TABLE%20traffic','year=notayear'])
def test_invalid_issue_requests(client,q):
    assert client.get('/api/v1/issues/traffic?'+q).status_code==422

def test_issue_default_and_zero_values(client):
    with closing(store.connect()) as c,c:
        c.execute("UPDATE traffic SET child_injured=0 WHERE scope='zip' AND year=2025")
    r=client.get('/api/v1/issues/traffic?metric=child_injured').json()
    assert r['year']==2025 and r['items'] and all(x['child_injured']==0 for x in r['items'])
    assert [x['entity'] for x in r['items']]==sorted(x['entity'] for x in r['items'])

def test_no_data_issues(env):
    with TestClient(web.app) as c:
        assert c.get('/api/v1/issues/traffic').status_code==503

def test_live_complete_periods_and_no_partial(client):
    # Controlled metadata only, not authenticated live records. Readiness validation is
    # separately tested in test_v63_release_gate.py; this verifies the period filter.
    with closing(store.connect()) as c,c:
        store.setmeta(c,mode='live',years=[2023,2024,2025],traffic_coverage=[
          {'year':2023,'end_exclusive':'2024-01-01'}, {'year':2024,'end_exclusive':'2025-01-01'},
          {'year':2025,'end_exclusive':'2025-08-01'}])
    r=client.get('/api/v1/issues/traffic').json()
    assert r['years']==[2023,2024] and r['year']==2024
    assert client.get('/api/v1/issues/traffic?year=2025').status_code==422
    with closing(store.connect()) as c,c:
        store.setmeta(c,traffic_coverage=[])
    r=client.get('/api/v1/issues/traffic').json()
    assert r['years']==[] and r['year'] is None and r['items']==[] and r['zip_count']==0

def test_matrix_same_global_cohort_and_formula(client):
    query='?sort=family_match&priorities=55,20,10,10,5'
    r=client.get('/api/v1/schools'+query).json()
    first=client.get('/api/v1/schools'+query+'&limit=1').json()
    assert r['ranking']==first['ranking'] and first['items'][0]['ranking']==r['items'][0]['ranking']
    assert sum(r['ranking']['weights'].values())==100
    for s in r['items']:
        q=s['ranking']; assert abs(sum(c['percentile']*c['weight']/100 for c in q['components'])-q['score'])<=.011

def test_primary_navigation_is_focused(client):
    html=client.get('/').text
    nav=html.split('<nav id="navlinks"')[1].split('</nav>')[0]
    assert re.findall(r'href="([^"]+)"',nav)==['/schools','/policy','/compare','/methodology','/status']
    for route in ('/about','/decision','/map','/research','/trends','/family-report','/status'):
        assert client.get(route).status_code==200
