"""Organize the platform around tasks and shared evidence, not user roles."""
import re
from test_app import client, env


def test_shared_navigation_names_and_routes(client):
    html=client.get('/').text
    nav=html.split('<nav id="navlinks"')[1].split('</nav>')[0]
    assert re.findall(r'href="([^"]+)"',nav)==['/schools','/policy','/compare','/methodology','/status']
    assert '>Explore schools<' in nav and '>Evidence<' in nav
    assert 'Parent matrix' not in nav and 'Government dashboard' not in nav
    for route in ('/schools','/decision','/compare','/policy','/map','/about','/methodology','/status','/family-report'):
        assert client.get(route).status_code==200


def test_one_workflow_and_cross_links(client):
    js=client.get('/static/app.js').text
    home=js.split('function home(){',1)[1].split('const matrixCategoryNames',1)[0]
    assert home.count('class="section shared-workflow card"')==1
    assert home.count('class="workflow-step"')==3
    assert re.findall(r'href="([^"]+)" data-workflow="[^"]+"',home)==['/decision','/compare','/policy']
    for old in ('parent-path','public-path','focus-paths','Choose your workspace','Two audiences','Government evidence dashboard','Parent decision matrix'):
        assert old not in js
    assert 'Explore wider evidence' in js and 'Explore and compare schools' in js
    assert 'One shared decision platform' in js
    css=client.get('/static/styles.css').text
    assert 'public-path' not in css and 'focus-path' not in css
    assert '.focus-trust{display:grid;' in css


def test_shared_comparison_and_evidence_require_no_role(client):
    schools=client.get('/api/v1/schools?sort=family_match').json()
    evidence=client.get('/api/v1/policy').json()
    issues=client.get('/api/v1/issues/traffic').json()
    assert schools['release']['release_id']==evidence['release_id']==issues['release_id']
    assert sum(schools['ranking']['weights'].values())==100
    assert evidence['schools']==schools['total']
