import os
from fastapi.testclient import TestClient
from ifms import app as web, ingest, store
from ifms.performance import ReleaseCache,generation
from contextlib import closing


def test_cache_lru_and_bytes():
    c=ReleaseCache(2,6);c.put('a',b'123');c.put('b',b'456');assert c.get('a')==b'123';c.put('c',b'789');assert c.get('b') is None and c.bytes==6
    c.put('x',b'1234567');assert c.get('x') is None
    c.put('a',b'1');assert c.bytes==4;c.clear();assert c.bytes==0


def test_cache_same_results_and_release_replacement(monkeypatch):
    assert ingest.refresh('demo')
    with TestClient(web.app) as c:
        a=c.get('/api/v1/schools?sort=family_match');b=c.get('/api/v1/schools?sort=family_match');assert a.json()==b.json();assert a.headers['x-ifms-cache']=='MISS' and b.headers['x-ifms-cache']=='HIT'
        original=generation(store.DB)
        # An operator replaces an existing release with an updated one.
        from shutil import copyfile
        dest=store.DB.with_suffix('.new');copyfile(store.DB,dest)
        with closing(store.connect(dest)) as db:db.execute("UPDATE schools SET name='Changed school' WHERE id='D001'");db.commit()
        os.replace(dest,store.DB);assert generation(store.DB)!=original
        after=c.get('/api/v1/schools?sort=family_match');assert after.headers['x-ifms-cache']=='MISS';assert any(x['name']=='Changed school' for x in after.json()['items'])
        monkeypatch.setenv('IFMS_REQUIRE_LIVE','1');assert c.get('/api/v1/schools?sort=family_match').status_code==503


def test_cache_disabled_and_filters(monkeypatch):
    assert ingest.refresh('demo')
    with TestClient(web.app) as c:
        a=c.get('/api/v1/schools?zip=10002');b=c.get('/api/v1/schools?zip=10002&limit=1');assert a.json()['total']==b.json()['total'] and len(b.json()['items'])==1
        monkeypatch.setenv('IFMS_DISABLE_CACHE','1');assert c.get('/api/v1/schools?zip=10002').headers['x-ifms-cache']=='MISS'


def test_overview_and_compression():
    assert ingest.refresh('demo')
    with TestClient(web.app) as c:
        r=c.get('/api/v1/overview').json();assert r['release']['mode']=='demo' and r['school_count']==8 and sum(b['schools'] for b in r['boroughs'])==8
        assert r['mapped']==sum(b['mapped'] for b in r['boroughs'])
        a=c.get('/api/v1/schools?sort=family_match',headers={'Accept-Encoding':'gzip'});assert a.headers['content-encoding']=='gzip' and a.headers['cache-control']=='no-store'
        assert c.get('/static/styles.css').headers['cache-control']=='public, max-age=3600'
        assert c.get('/').headers['cache-control']=='no-cache'
        assert 'geolocation=()' in c.get('/').headers['permissions-policy']


def test_overview_uses_valid_geography():
    assert ingest.refresh('demo')
    with closing(store.connect()) as db:
        db.execute("UPDATE schools SET lat=0,lon=0,zip='unknown' WHERE id='D001'");db.commit()
    with TestClient(web.app) as c:
        r=c.get('/api/v1/overview').json();assert r['school_count']==8 and r['mapped']==7 and r['postal']==7


def test_experience_assets_and_no_external_scripts():
    with TestClient(web.app) as c:
        r=c.get('/');assert 'id="evidence-dialog"' in r.text and 'id="compare-dock"' in r.text and 'experience.js?v=8.7' in r.text
        for url in ['/help','/privacy','/static/city-scene.svg','/static/favicon.svg','/static/experience.js']:
            assert c.get(url).status_code==200
        assert 'script-src \'self\'' in r.headers['content-security-policy']


def test_document_navigation_has_no_native_transition_opt_in():
    # Cross-document transitions can abort during redirects or rapid navigation.
    # Use CSS entry animation, and keep the stylesheet URL fresh for upgrades.
    with TestClient(web.app) as c:
        html=c.get('/').text
        css=c.get('/static/styles.css').text
        assert 'styles.css?v=8.7' in html
        assert '@view-transition' not in css
        assert '::view-transition-' not in css
        assert '.page-ready main{animation:fade-in' in css
        assert '.page-ready main{animation:none!important}' in css
        for asset in ('app.js','experience.js','decision.js'):
            assert 'startViewTransition' not in c.get('/static/'+asset).text
