"""The approved visual system is self-contained and keeps source evidence intact."""
import re
import pytest
from test_app import client, env

@pytest.mark.parametrize('asset,mime',[
 ('community-hero.webp','image/webp'),('campus-context.webp','image/webp'),('school-day.webp','image/webp'),
 ('brand.svg','image/svg+xml'),('map-art.svg','image/svg+xml'),('report-art.svg','image/svg+xml'),
])
def test_local_visual_assets(client,asset,mime):
    r=client.get('/static/'+asset)
    assert r.status_code==200 and r.headers['content-type'].startswith(mime)
    assert len(r.content)<100_000
    assert r.headers['cache-control']=='public, max-age=3600'

def test_visual_release_and_routes(client):
    page=client.get('/')
    assert 'styles.css?v=8.7' in page.text and 'app.js?v=8.7' in page.text
    assert '/static/brand.svg?v=8.7' in page.text
    assert client.get('/openapi.json').json()['info']['version']=='8.7.0'
    for route in ('/schools','/decision','/map','/compare','/policy','/research','/status','/help','/family-report','/passport/D001','/history/D001','/nearby','/trends','/methodology','/privacy','/team','/about'):
        assert client.get(route).status_code==200

def test_home_preview_and_provenance(client):
    catalog=client.get('/api/v1/schools?sort=name&limit=3').json()
    assert len(catalog['items'])==3
    for s in catalog['items']:
        r=client.get('/api/v1/schools/'+s['id']+'?view=compact').json()
        assert r['release']['release_id']==catalog['release']['release_id']
        assert r['school']['id']==s['id']
        assert 'education' not in r
        assert len({x['metric'] for x in r['education_summary']})==len(r['education_summary'])
