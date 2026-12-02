"""Render the bundled real data through the actual frontend without publisher or browser navigation.
Complements the native browser acceptance, does not replace it.
"""
import base64,json,mimetypes,os,re,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    if not __debug__:raise RuntimeError('Run without Python optimization.')
    chromium=os.environ.get('IFMS_CHROMIUM')
    out=os.environ.get('IFMS_UI_PREVIEWS')
    if out:Path(out).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ifms-real-ui-') as tmp:
        for key in list(os.environ):
            if key.startswith('IFMS_') or key=='SOCRATA_APP_TOKEN':os.environ.pop(key)
        os.environ.update(IFMS_DATA_DIR=tmp,IFMS_REQUIRE_LIVE='1',IFMS_AUTO_REFRESH='0')
        from seed_live import seed,digest
        seed(tmp);db=Path(tmp)/'release.sqlite';before=digest(db)
        from fastapi.testclient import TestClient
        from ifms.app import app
        static=ROOT/'ifms/static';html=re.sub(r'<script\b[^>]*>.*?</script>|<link\b[^>]*>','',(static/'index.html').read_text(),flags=re.S)
        css=(static/'styles.css').read_text();js='\n'.join((static/name).read_text() for name in ('experience.js','decision.js','app.js'))
        with TestClient(app) as api,sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chromium or None,headless=True)
            assets={p.name:'data:'+mimetypes.guess_type(p.name)[0]+';base64,'+base64.b64encode(p.read_bytes()).decode() for p in static.iterdir() if p.suffix in ('.webp','.svg')}
            query='/schools?zip=11374&grade=5&sort=family_match'
            expected=api.get('/api/v1'+query).json();assert len(expected['items'])==4
            school=expected['items'][0]
            routes=[('/', 'homepage'),(query,'matrix'),('/schools/'+school['id'],'profile'),('/policy','evidence')]
            for width in (390,1440):
                for route,label in routes:
                    page=browser.new_page(viewport={'width':width,'height':950});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',lambda r:r.abort())
                    def get(url):
                        assert url.startswith('/api/v1/');r=api.get(url);return {'status':r.status_code,'body':r.text}
                    page.expose_function('fixtureGet',get);page.set_content(html);page.add_style_tag(content=css)
                    parts=urlsplit(route);state={'pathname':parts.path,'search':'?'+parts.query if parts.query else '', 'hash':'','href':route}
                    prelude=f'const location={json.dumps(state)};const localStorage={{getItem:k=>null,setItem:(k,v)=>{{}}}};const fetch=async(url,options)=>{{const r=await window.fixtureGet(url);return new Response(r.body,{{status:r.status,headers:{{"Content-Type":"application/json"}}}})}};'
                    page.add_script_tag(content='(()=>{'+prelude+js+'})();');expect(page.locator('html')).to_have_class(re.compile(r'\bpage-ready\b'),timeout=15000)
                    expect(page.locator('#release-banner')).to_contain_text('Publisher data release');expect(page.locator('main h1')).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2'),(label,width)
                    page.evaluate('''async assets=>{for(const img of document.querySelectorAll('img[src^="/static/"]')){const name=img.getAttribute('src').split('/').at(-1).split('?')[0];if(assets[name]){img.loading='eager';img.src=assets[name];await img.decode()}}}''',assets)
                    if label=='homepage':
                        expect(page.locator('.ribbon-metric strong').first).to_have_text('747')
                        expect(page.locator('.ribbon-metric').nth(1)).to_contain_text('School-quality report rows')
                    if label=='matrix':
                        rows=page.locator('.decision-matrix tbody tr');expect(rows).to_have_count(4)
                        assert rows.evaluate_all('els=>els.map(el=>el.dataset.schoolId)')==[s['id'] for s in expected['items']]
                        scores=page.locator('.matrix-score strong').all_text_contents();page.locator('#matrix-density').click();expect(page.locator('.matrix-meter').first).not_to_be_visible();assert scores==page.locator('.matrix-score strong').all_text_contents();page.locator('#matrix-density').click()
                    if label=='profile':expect(page.locator('h1')).to_have_text(school['name']);expect(page.locator('.compact-education .metric-row').first).to_be_visible()
                    if label=='evidence':expect(page.locator('.evidence-guide button')).to_have_count(3);expect(page.locator('.policy-tile')).to_contain_text('747')
                    assert not errors,errors
                    page.evaluate('window.scrollTo(0,0)');page.wait_for_timeout(100)
                    if out:page.screenshot(path=str(Path(out)/f'{label}-{width}.png'),full_page=True,animations='disabled')
                    page.close();print(f'Live snapshot frontend: {label} at {width}px passed',flush=True)
            browser.close()
        assert digest(db)==before
if __name__=='__main__':main()
