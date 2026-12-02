"""Offline Chromium UI integration checks with real JS/CSS and disposable demo API.

No browser URL navigation or external requests. API requests are fulfilled in
process using FastAPI TestClient. A fixture location/storage object captures
navigation targets. This complements, never replaces, browser_check.py.
"""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import os
import sys
import tempfile
import re
import json
import base64
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright, expect
from browser_contract import check_shared_home, check_reduced_motion_home

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    with tempfile.TemporaryDirectory(prefix='ifms-ui-fixture-') as tmp:
        chromium = os.environ.get('IFMS_CHROMIUM')
        previews = os.environ.get('IFMS_UI_PREVIEWS')
        if previews: Path(previews).mkdir(parents=True,exist_ok=True)
        for k in list(os.environ):
            if k.startswith('IFMS_') or k == 'SOCRATA_APP_TOKEN':
                os.environ.pop(k)
        os.environ.update(IFMS_DATA_DIR=tmp, IFMS_REQUIRE_LIVE='0', IFMS_AUTO_REFRESH='0')
        from fastapi.testclient import TestClient
        from ifms import ingest, app, store
        from contextlib import closing
        assert ingest.refresh('demo')
        static = ROOT / 'ifms/static'
        html = re.sub(r'<script\b[^>]*>.*?</script>|<link\b[^>]*>', '', (static/'index.html').read_text(), flags=re.S)
        css = (static/'styles.css').read_text()
        js = (static/'experience.js').read_text() + '\n' + (static/'decision.js').read_text() + '\n' + (static/'app.js').read_text()
        with TestClient(app.app) as api, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=chromium or None)
            context = browser.new_context()
            storage = {}
            catalog = api.get('/api/v1/schools?sort=name&limit=100').json()['items']
            mapped = api.get('/api/v1/map/schools').json()['items']
            one = mapped[0]
            two = next(x for x in catalog if x['id'] != one['id'])
            errors = []
            internal_links = set()
            def render(route, width=1280, reduced=False):
                print(f'Chromium component: {route} · {width}px',flush=True)
                page = context.new_page()
                page.set_viewport_size({'width':width,'height':900})
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.route('**/*',lambda r:r.abort())
                page.emulate_media(reduced_motion='reduce' if reduced else 'no-preference')
                def get(url):
                    assert url.startswith('/api/v1/'), url
                    r = api.get(url)
                    return {'status':r.status_code,'body':r.text}
                page.expose_function('fixtureGet',get)
                page.set_content(html)
                page.add_style_tag(content=css)
                parts = urlsplit(route)
                state = {'pathname':parts.path,'search': '?' + parts.query if parts.query else '', 'hash':parts.fragment, 'href':route}
                # Lexical test doubles, not modifications to application source.
                prelude = f'''const location = window.fixtureLocation = {json.dumps(state)};
const storage = window.fixtureStorage = {json.dumps(storage)};
const localStorage = {{getItem:k=>storage[k]??null,setItem:(k,v)=>storage[k]=v}};
const fetch = async(url,options)=>{{const r=await window.fixtureGet(url);return new Response(r.body,{{status:r.status,headers:{{'Content-Type':'application/json'}}}})}};
'''
                page.add_script_tag(content='(()=>{\n'+prelude+js+'\n})();')
                expect(page.locator('html')).to_have_class(re.compile(r'\bpage-ready\b'),timeout=15000)
                expect(page.locator('main h1')).to_be_visible()
                expect(page.locator('main h1')).not_to_have_text('We couldn’t load this information.')
                assert not page.evaluate("Array.from(document.styleSheets).some(s => Array.from(s.cssRules).some(r => r.constructor.name === 'CSSViewTransitionRule'))")
                assert page.locator('main').evaluate("el=>getComputedStyle(el).animationName") == ('none' if reduced else 'fade-in')
                # The offline fixture has no origin. Populate local image elements with the exact
                # served asset bytes so screenshots and decode assertions cover the real artwork.
                assets={}
                for name in ('brand.svg','community-hero.webp','campus-context.webp','map-art.svg','report-art.svg','city-scene.svg','school-day.webp'):
                    response=api.get('/static/'+name)
                    assert response.status_code==200
                    assets[name]='data:'+mimetypes.guess_type(name)[0]+';base64,'+base64.b64encode(response.content).decode()
                page.evaluate('''async assets=>{for(const img of document.querySelectorAll('img[src^="/static/"]')){const name=img.getAttribute('src').split('/').at(-1).split('?')[0];if(assets[name]){img.loading="eager";img.src=assets[name];await img.decode()}}}''',assets)
                internal_links.update(page.locator('a[href^="/"]').evaluate_all('els=>els.map(el=>el.getAttribute("href"))'))
                return page
            def close(page):
                storage.update(page.evaluate('window.fixtureStorage'))
                page.close()
            page = render('/')
            check_shared_home(page)
            expect(page.locator('#home-preview')).to_have_count(0)
            if previews:
                page.evaluate('window.scrollTo(0,0)')
                page.screenshot(path=str(Path(previews)/'homepage.png'),full_page=True,animations='disabled')
            page.locator('#home-search').fill('11374')
            page.locator('#home-form select[name=grade]').select_option('5')
            page.locator('#home-form select[name=borough]').select_option('Queens')
            page.locator('#home-form select[name=priorities]').select_option('55,20,10,10,5')
            fields=page.locator('#home-form').evaluate('form=>Object.fromEntries(new FormData(form))')
            assert fields=={'q':'11374','grade':'5','borough':'Queens','priorities':'55,20,10,10,5','sort':'family_match'},fields
            expect(page.locator('#home-form')).to_have_attribute('action','/schools')
            assert page.locator('.community-image img').evaluate('img=>img.naturalWidth>0')
            page.locator('[data-explain]').click()
            expect(page.locator('#evidence-dialog')).to_be_visible()
            page.keyboard.press('Escape')
            expect(page.locator('#evidence-dialog')).not_to_be_visible()
            expect(page.locator('[data-explain]')).to_be_focused()
            page.locator('#home-search').fill(one['id'])
            expect(page.locator('#school-suggestions option')).to_have_count(1)
            close(page)
            for school in (one,two):
                page=render('/schools?q='+school['id'])
                expect(page.locator('#results')).to_contain_text('1 schools found')
                page.locator('[data-pick]').click()
                expect(page.locator('#compare-dock')).not_to_be_visible()
                expect(page.locator('#compare-count')).to_have_text(str(len(json.loads(storage.get('ifms-picks','[]')))+1))
                expect(page.locator('.matrix-section a[href="/compare"]')).to_be_visible()
                close(page)
            page=render('/compare')
            for school in (one,two):expect(page.locator('#comparison')).to_contain_text(school['name'])
            close(page)
            page=render('/schools?sort=family_match')
            expect(page.locator('main h1')).to_have_text('School decision matrix')
            expect(page.locator('main a[href="/policy"]')).to_be_visible()
            expected=api.get('/api/v1/schools?sort=family_match&limit=24').json()
            table=page.locator('.decision-matrix')
            expect(table.locator('tbody tr')).to_have_count(len(expected['items']))
            assert table.locator('tbody tr').evaluate_all('els=>els.map(e=>e.dataset.schoolId)')==[x['id'] for x in expected['items']]
            for school in expected['items']:
                tr=table.locator('[data-school-id="'+school['id']+'"]')
                if school['ranking']['score'] is not None:
                    expect(tr.locator('.matrix-score strong')).to_contain_text(str(school['ranking']['score']).rstrip('0').rstrip('.') if isinstance(school['ranking']['score'],float) else str(school['ranking']['score']))
                for comp in school['ranking']['components']:
                    if comp['weight']>0 and comp['percentile'] is not None:
                        meter=tr.locator('[data-key="'+comp['key']+'"] .matrix-meter i')
                        assert abs(float(meter.evaluate("el=>parseFloat(el.style.width)"))-comp['percentile'])<0.0001
            before=table.locator('.matrix-score strong').all_text_contents()
            raw_before=table.locator('.matrix-cell strong').all_text_contents()
            page.locator('#matrix-density').click();expect(page.locator('#matrix-density')).to_have_attribute('aria-pressed','true')
            expect(table.locator('.matrix-meter').first).not_to_be_visible()
            assert raw_before==table.locator('.matrix-cell strong').all_text_contents() and before==table.locator('.matrix-score strong').all_text_contents()
            page.locator('#matrix-density').click();expect(table.locator('.matrix-meter').first).to_be_visible()
            if page.locator('.matrix-pan').is_visible():
                page.locator('#matrix-next').click();assert page.locator('.matrix-scroll').evaluate('el=>el.scrollLeft')>0
                page.locator('#matrix-prev').click();assert page.locator('.matrix-scroll').evaluate('el=>el.scrollLeft')==0
            page.locator('#matrix-group').select_option('0')
            expect(table.locator('[data-matrix-group="1"]').first).not_to_be_visible()
            expect(table.locator('[data-matrix-group="0"]').first).to_be_visible()
            assert before==table.locator('.matrix-score strong').all_text_contents()
            page.locator('#matrix-group').select_option('all')
            expect(table.locator('[data-matrix-group="1"]').first).to_be_visible()
            if previews:page.screenshot(path=str(Path(previews)/'parent-matrix.png'),full_page=True,animations='disabled')
            expect(page.locator('.family-controls')).to_have_count(2)
            panel=page.locator('#family-priorities')
            expect(panel).to_have_count(1)
            expect(page.locator('#family-programs')).to_be_visible()
            panel.locator('summary').click()
            panel.locator('[data-priorities="55,20,10,10,5"]').click()
            expect(panel.locator('#priority-0')).to_have_value('55')
            panel.locator('#apply-priorities').click()
            target=page.evaluate('window.fixtureLocation.href')
            assert parse_qs(urlsplit(target).query)['priorities']==['55,20,10,10,5']
            close(page)
            page=render(target)
            expect(page.locator('#family-priorities')).to_have_attribute('open','')
            expect(page.locator('#priority-0')).to_have_value('55')
            expect(page.locator('.ranking-intro')).to_be_visible()
            program=page.locator('#family-programs')
            program.locator('summary').click()
            program.locator('[data-fit=fit_stem]').check()
            program.locator('#apply-fit').click()
            target=page.evaluate('window.fixtureLocation.href')
            assert parse_qs(urlsplit(target).query)['fit']==['fit_stem']
            assert parse_qs(urlsplit(target).query)['priorities']==['55,20,10,10,5']
            close(page)
            page=render(target)
            expect(page.locator('[data-fit=fit_stem]')).to_be_checked()
            close(page)
            page=render('/schools?sort=traffic')
            expect(page.locator('.ranking-intro')).to_contain_text('Nearby traffic context')
            expect(page.locator('.rank-number').first).to_be_visible()
            close(page)
            page=render('/schools?sort=name')
            expect(page.locator('.rank-number')).to_have_count(0)
            close(page)
            page=render('/schools/'+one['id']+'?radius=250')
            expect(page.locator('h1')).to_have_text(one['name'])
            expect(page.locator('main')).to_contain_text('250 m')
            expect(page.locator('.compact-education .more-evidence').first).to_be_visible()
            disclosure=page.locator('.compact-education .more-evidence').first
            expect(disclosure.locator('.metric-row').first).not_to_be_visible()
            disclosure.locator(':scope > summary').click();expect(disclosure.locator('.metric-row').first).to_be_visible()
            disclosure.locator(':scope > summary').click()
            expect(page.locator('.passport-summary a')).to_have_attribute('href','/passport/'+one['id'])
            expect(page.locator('.location-card a')).to_have_attribute('href','/map?school='+one['id'])
            page.locator('#share-profile').click()
            expect(page.locator('#share-panel')).to_be_visible()
            expect(page.locator('#share-url')).to_have_value('http://localhost:8000/schools/'+one['id'])
            page.locator('#copy-profile').click();expect(page.locator('#share-result')).not_to_be_empty()
            page.locator('#share-profile').click();expect(page.locator('#share-panel')).not_to_be_visible()
            if previews:page.screenshot(path=str(Path(previews)/'profile.png'),full_page=True,animations='disabled')
            close(page)
            page=render('/map?school='+one['id']);expect(page.locator('.map-popup')).to_contain_text(one['name']);close(page)
            page=render('/research?year=2023')
            expect(page.get_by_text('Validation checks')).to_be_visible()
            expect(page.get_by_text('Download aggregate CSV')).to_have_attribute('href','/api/v1/evidence.csv?year=2023')
            close(page)
            page=render('/map')
            page.locator('[data-map]').first.click()
            expect(page.locator('.map-popup')).to_contain_text(one['name'])
            close(page)
            page=render('/map?layer=attendance_rate');expect(page.locator('.map-legend')).to_contain_text('Average student attendance');page.locator('[data-map]').first.click();expect(page.locator('.map-popup')).to_contain_text('Average student attendance');close(page)
            page=render('/decision');page.locator('#guide-phrase').fill('grade 5, ZIP 11374, smaller classes');page.locator('#guide-interpret').click();expect(page.locator('#guide-zip')).to_have_value('11374');expect(page.locator('#guide-grade')).to_have_value('5');expect(page.locator('[name=guide-preset][value=attention]')).to_be_checked();page.locator('[data-guide-fit=fit_arts]').check();page.locator('#decision-guide button[type=submit]').click();target=page.evaluate('window.fixtureLocation.href');assert parse_qs(urlsplit(target).query)['priorities']==['25,40,20,10,5'];assert parse_qs(urlsplit(target).query)['fit']==['fit_arts'];close(page)
            page=render('/passport/'+one['id']);expect(page.locator('.passport-card')).to_have_count(10);expect(page.locator('h1')).to_have_text(one['name']);expect(page.locator('.hash-line')).to_contain_text('SHA-256');close(page)
            page=render('/history/'+one['id']);expect(page.locator('h1')).to_have_text(one['name']);expect(page.locator('main')).to_contain_text('Historical education records');close(page)
            page=render('/nearby');page.locator('#near-anchor').select_option(one['id']);page.locator('#nearby-form button[type=submit]').click();expect(page.locator('#near-results')).to_contain_text(one['name']);expect(page.locator('#near-results')).to_contain_text('0 m');assert page.evaluate('window.fixtureLocation.href')=='/nearby';close(page)
            page=render('/family-report?ids='+one['id']+','+two['id']);expect(page.locator('main')).to_contain_text(one['name']);expect(page.locator('#report-download')).to_be_visible();page.locator('#report-priority').select_option('55,20,10,10,5');assert parse_qs(urlsplit(page.evaluate('window.fixtureLocation.href')).query)['priorities']==['55,20,10,10,5'];close(page)
            page=render('/policy')
            expect(page.locator('main h1')).to_have_text('Education & neighborhood evidence')
            expect(page.locator('.evidence-guide button')).to_have_count(3)
            page.locator('.evidence-guide button').last.click();expect(page.locator('main > section.section.card > details')).to_have_attribute('open','')
            expect(page.locator('main > section.section.card > details > summary')).to_be_focused()
            page.locator('main > section.section.card > details > summary').click()
            page.locator('.evidence-guide button').first.click()
            expect(page.locator('main a[href="/schools"]')).to_be_visible()
            expect(page.locator('.issue-table tbody tr')).to_have_count(len(api.get('/api/v1/issues/traffic').json()['items']))
            page.locator('#issue-metric').select_option('child_injured')
            expect(page.locator('.issue-table thead')).to_contain_text('Injured pedestrians aged 5–11')
            page.locator('#issue-year').select_option('2023')
            expect(page.locator('#issue-year')).to_have_value('2023')
            expect(page.locator('.issue-table tbody tr')).to_have_count(len(api.get('/api/v1/issues/traffic?year=2023&metric=child_injured').json()['items']))
            if previews:page.screenshot(path=str(Path(previews)/'evidence.png'),full_page=True,animations='disabled')
            close(page)
            for route in ('/methodology','/status','/about','/team','/policy','/help','/privacy','/trends'):
                page=render(route)
                if route=='/about':
                    expect(page.locator('main')).to_contain_text('One shared decision platform')
                    expect(page.locator('main')).not_to_contain_text('Two focused workspaces')
                close(page)
            # Every secondary route should also fit a small phone viewport.
            for route in ('/compare','/map','/research','/methodology','/status','/about','/team','/help','/privacy','/trends','/history/'+one['id']):
                page=render(route,390)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2'), (route,390)
                close(page)
            for width in (320,390,768,1024,1440):
                for route in ('/','/schools?sort=family_match','/decision','/nearby','/schools/'+one['id'],'/passport/'+one['id'],'/family-report?ids='+one['id']+','+two['id'],'/policy'):
                    page=render(route,width)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2'),(route,width,page.evaluate('document.documentElement.scrollWidth'))
                    if width in (320,390,768,1024):
                        page.locator('#nav-toggle').click()
                        expect(page.locator('#navlinks')).to_be_visible()
                    close(page)
            page=render('/',reduced=True)
            check_reduced_motion_home(page)
            print('Shared native/offline unified homepage reduced-motion contract passed.',flush=True)
            close(page)
            # Validate every distinct internal link captured from the rendered main routes.
            from urllib.parse import urldefrag
            for link in sorted(internal_links):
                url=urldefrag(link)[0]
                if url.startswith('//'):continue
                result=api.get(url)
                assert 200<=result.status_code<400,(link,result.status_code)
            print(f'Internal rendered-link audit passed: {len(internal_links)} distinct links.',flush=True)
            # Disposable API-backed fixtures for the user's actual empty-card problem.
            # This mutates only the temporary demo database, not any real release.
            count=len(store.EDUCATION)
            with closing(store.connect()) as c,c:
                c.execute('DELETE FROM education WHERE school_id=?',(one['id'],))
            for width in (320,1440):
                page=render('/schools/'+one['id'],width)
                expect(page.locator('#compare-dock')).not_to_be_visible()
                expect(page.locator('.compact-education .metric-row')).to_have_count(0)
                expect(page.locator('.compact-education .evidence-group')).to_have_count(0)
                gap=page.locator('.compact-education .evidence-gaps')
                expect(gap).to_have_count(1)
                expect(gap.locator('.pill')).to_have_text(str(count))
                expect(gap.locator('li').first).not_to_be_visible()
                gap.locator('summary').click()
                expect(gap.locator('li')).to_have_count(count)
                expect(gap.locator('li').first).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
                gap.locator('summary').click()
                if width==1440 and previews:
                    page.screenshot(path=str(Path(previews)/'no-education-preview.png'),full_page=True,animations='disabled')
                close(page)
            page=render('/passport/'+one['id']);expect(page.locator('.passport-card')).to_have_count(1);expect(page.locator('.evidence-gaps .pill')).to_have_text('9');close(page)
            page=render('/compare');expect(page.locator('#comparison tbody')).not_to_contain_text('Not comparable');expect(page.locator('#comparison .evidence-gaps')).to_be_visible();close(page)
            page=render('/schools?q='+one['id']);expect(page.locator('.indicator-panel')).to_have_count(0);close(page)
            with closing(store.connect()) as c,c:
                for key,yr,value,state in [('ela_proficiency','2023–2024',88,'demo'),('ela_proficiency','2024–2025',0,'demo'),('class_size','2023–2024',19,'demo'),('class_size','2024–2025',None,'suppressed'),('fit_stem','2024–2025',0,'demo'),('attendance_rate','2024–2025',92,'demo')]:
                    c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',(one['id'],key,yr,value,state,'https://infohub.nyced.org/example','Controlled browser fixture; fictional only.'))
            page=render('/schools/'+one['id'],1280)
            expect(page.locator('.compact-education .metric-row')).to_have_count(3)
            expect(page.locator('[data-metric=ela_proficiency] dd')).to_have_text('0%')
            expect(page.locator('#profile-history-preview .snapshot-series')).to_have_count(1)
            expect(page.locator('#profile-history-preview')).to_contain_text('88%')
            expect(page.locator('#profile-history-preview')).to_contain_text('0%')
            expect(page.locator('[data-metric=fit_stem] dd')).to_have_text('Documented no')
            expect(page.locator('[data-metric=class_size]')).to_have_count(0)
            expect(page.locator('.compact-education .evidence-gaps .pill')).to_have_text(str(count-3))
            if previews:
                page.screenshot(path=str(Path(previews)/'mixed-education-preview.png'),full_page=True,animations='disabled')
            close(page)
            page=render('/history/'+one['id']);expect(page.locator('main')).to_contain_text('88%');close(page)
            # Research coverage views must also render cleanly with zero available education records.
            with closing(store.connect()) as c,c:
                c.execute('DELETE FROM education')
            page=render('/policy');expect(page.locator('#policy-bars')).to_contain_text('No usable education indicators');expect(page.locator('#policy-indicator option')).to_have_count(1);close(page)
            page=render('/map?layer=attendance_rate');expect(page.locator('.map-legend')).to_contain_text('No usable values for this layer');expect(page.locator('.layer-gradient')).to_have_count(0);close(page)
            print('Compact evidence cases passed: all missing, mixed, suppressed latest year, valid zero, documented no, prior records, comparison omission and absent map/policy layers.',flush=True)
            assert not errors,errors
            context.close()
            browser.close()
            print('Offline Chromium components passed: real app templates, CSS, demo API responses, priority and program controls, overlays, focus, comparison, research links, map selection, guided discovery, evidence passports, school history, private proximity, family reports, map evidence layers, all main pages, responsive widths (320/390/768/1024/1440), CSS-only entry animation, disabled native document transitions and reduced motion.')

if __name__=='__main__':main()
