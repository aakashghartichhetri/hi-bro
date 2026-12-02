"""Browser acceptance against either demo or live, dynamically uses catalog DBNs."""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import argparse,os,re
from urllib.parse import urlencode,quote,urlsplit,parse_qs
import httpx
from playwright.sync_api import sync_playwright,expect
from browser_contract import check_shared_home, check_reduced_motion_home
p=argparse.ArgumentParser();p.add_argument('--base',default='http://127.0.0.1:8000');p.add_argument('--require-live',action='store_true');p.add_argument('--screenshots',default=None);a=p.parse_args();base=a.base.rstrip('/')
with httpx.Client(base_url=base,timeout=30,trust_env=False) as c:
    def get(u):r=c.get(u);r.raise_for_status();return r.json()
    ready=get('/api/v1/ready'); mode='live' if a.require_live else 'demo';assert ready['mode']==mode,'Browser mode mismatch: use --require-live for live or a separate demo server.'
    catalog=get('/api/v1/schools?limit=100'); assert catalog['total']>=2
    mapped=get('/api/v1/map/schools')['items'];assert mapped,'No mapped school records'
    one=mapped[0]; two=next(x for x in catalog['items'] if x['id']!=one['id']); release=get('/api/v1/research')['release'];yrs=release['years'];year=yrs[0]
    profile=get('/api/v1/schools/'+quote(one['id'])); passport=get('/api/v1/schools/'+quote(one['id'])+'/passport')
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,executable_path=os.getenv('IFMS_CHROMIUM') or None)
    page=browser.new_page(viewport={'width':1280,'height':900});errors=[];page.on('pageerror',lambda err:errors.append(f'{page.url}: {err}'))
    page.route('https://tile.openstreetmap.org/**',lambda route:route.abort())
    def ready_page():
        expect(page.locator('html')).to_have_class(re.compile(r'\bpage-ready\b'),timeout=30000)
        expect(page.locator('main h1')).to_be_visible(timeout=15000)
        expect(page.locator('main h1')).not_to_have_text('We couldn’t load this information.')
        assert not page.evaluate("Array.from(document.styleSheets).some(s => Array.from(s.cssRules).some(r => r.constructor.name === 'CSSViewTransitionRule'))"), 'Native document transition opt-in must stay disabled'
        assert not errors, errors
    def visit(route):
        page.goto(base+route)
        ready_page()
    visit('/');expect(page.locator('#release-banner')).to_contain_text('Publisher data release' if a.require_live else 'DEMONSTRATION MODE');expect(page.locator('#home-search')).to_be_visible();check_shared_home(page);assert page.locator('.community-image img').evaluate('img=>img.complete && img.naturalWidth>0')
    if release.get('withheld_traffic_periods'):
        expect(page.locator('#release-banner')).to_contain_text('Traffic data withheld for')
        for item in release['withheld_traffic_periods']:expect(page.locator('#release-banner')).to_contain_text(str(item['year']))
    # Follow the actual unified-workflow links, then return via the shared brand.
    for key,route in (('discover','/decision'),('compare','/compare'),('evidence','/policy')):
        page.locator(f'[data-workflow="{key}"]').click();expect(page).to_have_url(base+route);ready_page()
        page.locator('.brand').click();expect(page).to_have_url(base+'/');ready_page();check_shared_home(page)
    page.locator('[data-explain]').click();expect(page.locator('#evidence-dialog')).to_be_visible();page.keyboard.press('Escape');expect(page.locator('#evidence-dialog')).not_to_be_visible();expect(page.locator('[data-explain]')).to_be_focused();
    page.locator('#home-search').fill(one['id']);expect(page.locator('#school-suggestions option')).to_have_count(1);page.locator('#home-search').press('Enter');expect(page.locator('#results')).to_contain_text('1 schools found');page.locator('[data-pick]').first.click();expect(page.locator('#compare-dock')).not_to_be_visible();expect(page.locator('#compare-count')).to_have_text('1');expect(page.locator('.matrix-section a[href="/compare"]')).to_be_visible()
    visit('/schools?'+urlencode({'q':two['id']}));expect(page.locator('#results')).to_contain_text('1 schools found');page.locator('[data-pick]').first.click()
    visit('/compare');expect(page.locator('#comparison')).to_contain_text(one['name']);expect(page.locator('#comparison')).to_contain_text(two['name'])
    visit('/schools?sort=traffic');expect(page.locator('.decision-matrix')).to_be_visible();expect(page.locator('.ranking-intro')).to_contain_text('Nearby traffic context');expect(page.locator('.rank-number').first).to_be_visible();page.locator('#rank-sort').select_option('name');expect(page).to_have_url(re.compile(r'.*sort=name.*'));expect(page.locator('#results')).to_contain_text('schools found');expect(page.locator('.rank-number')).to_have_count(0)
    visit('/schools?sort=family_match');expect(page.locator('main h1')).to_have_text('School decision matrix');expect(page.locator('main a[href="/policy"]')).to_be_visible()
    # Both priority and program panels share the family-controls class.
    priorities = page.locator('#family-priorities')
    if page.locator('#matrix-group').count():
        view=page.locator('#matrix-group'); options=view.locator('option').all();before=page.locator('.matrix-score strong').all_text_contents()
        page.locator('#matrix-density').click();expect(page.locator('#matrix-density')).to_have_attribute('aria-pressed','true')
        assert before==page.locator('.matrix-score strong').all_text_contents()
        page.locator('#matrix-density').click();expect(page.locator('#matrix-density')).to_have_attribute('aria-pressed','false')
        if len(options)>1:
            view.select_option(options[1].get_attribute('value'));assert before==page.locator('.matrix-score strong').all_text_contents();view.select_option('all')
    expect(priorities).to_have_count(1)
    expect(priorities).to_be_visible()
    expect(page.locator('#family-programs')).to_have_count(1)
    expect(page.locator('#family-programs')).to_be_visible()
    expect(priorities.locator('#apply-priorities')).to_have_count(1)
    expect(page.locator('#family-programs #apply-fit')).to_have_count(1)
    if priorities.get_attribute('open') is None:
        priorities.locator('summary').click()
    priorities.locator('[data-priorities="55,20,10,10,5"]').click()
    priorities.locator('#apply-priorities').click()
    expect(page).to_have_url(re.compile(r'.*priorities=.*'))
    ready_page()
    assert parse_qs(urlsplit(page.url).query)['priorities']==['55,20,10,10,5']
    expect(page.locator('.ranking-intro')).to_be_visible()
    expect(page.locator('#priority-0')).to_have_value('55')
    expect(page.locator('#priority-4')).to_have_value('5')
    program=page.locator('#family-programs')
    program.locator('summary').click()
    program.locator('[data-fit=fit_stem]').check()
    program.locator('#apply-fit').click()
    expect(page).to_have_url(re.compile(r'.*fit=fit_stem.*'))
    ready_page()
    expect(page.locator('[data-fit=fit_stem]')).to_be_checked()
    assert parse_qs(urlsplit(page.url).query)['priorities']==['55,20,10,10,5']
    visit('/schools/'+quote(one['id']));expect(page.locator('h1')).to_have_text(one['name']);page.locator('#share-profile').click();expect(page.locator('#share-url')).to_have_value(base+'/schools/'+quote(one['id']));page.locator('#share-profile').click();expect(page.locator('#share-panel')).not_to_be_visible();expect(page.locator('.location-card a')).to_have_attribute('href','/map?school='+quote(one['id']));expect(page.locator('.compact-education .metric-row')).to_have_count(sum(x['value'] is not None for x in profile['education_summary']));page.locator('#radius').select_option('250');expect(page).to_have_url(base+'/schools/'+quote(one['id'])+'?radius=250');expect(page.locator('main')).to_contain_text('250 m')
    visit('/research');expect(page.get_by_text('Validation checks')).to_be_visible();page.locator('#research-year').select_option(str(year));expect(page).to_have_url(re.compile(r'.*year='+str(year)+r'(?:&.*)?$'));ready_page();expect(page.get_by_text('Validation checks')).to_be_visible();expect(page.get_by_text('Download aggregate CSV')).to_have_attribute('href',f'/api/v1/evidence.csv?year={year}')
    with page.expect_download() as info:page.get_by_text('Download aggregate CSV').click()
    assert info.value.suggested_filename==f'ifms-aggregates-{year}.csv'
    visit('/map?school='+quote(one['id']));expect(page.locator('.map-popup')).to_contain_text(one['name']);visit('/map');expect(page.locator('#maplist')).to_contain_text(f'{len(mapped):,} mapped schools');page.locator('[data-map]').first.click();expect(page.locator('.map-popup')).to_contain_text(one['name'])
    visit('/map?layer=attendance_rate');expect(page.locator('.map-legend')).to_contain_text('Average student attendance');page.locator('[data-map]').first.click();expect(page.locator('.map-popup')).to_contain_text('Average student attendance')
    visit('/decision');page.locator('#guide-phrase').fill('grade 5, ZIP 11374, smaller classes');page.locator('#guide-interpret').click();expect(page.locator('#guide-zip')).to_have_value('11374');expect(page.locator('#guide-grade')).to_have_value('5');expect(page.locator('[name=guide-preset][value=attention]')).to_be_checked();page.locator('#decision-guide button[type=submit]').click();expect(page).to_have_url(re.compile('.*priorities=.*'));ready_page()
    visit('/passport/'+quote(one['id']));expect(page.locator('.passport-card')).to_have_count(passport['available_count']);expect(page.locator('h1')).to_have_text(one['name'])
    visit('/history/'+quote(one['id']));expect(page.locator('main')).to_contain_text('Historical education records')
    visit('/nearby');page.locator('#near-anchor').select_option(one['id']);page.locator('#nearby-form button[type=submit]').click();expect(page.locator('#near-results')).to_contain_text(one['name']);expect(page.locator('#near-results')).to_contain_text('0 m')
    visit('/family-report?'+urlencode({'ids':one['id']+','+two['id']}));expect(page.locator('#report-download')).to_be_visible();expect(page.locator('main')).to_contain_text(one['name'])
    with page.expect_download() as family_download:page.locator('#report-download').click()
    assert family_download.value.suggested_filename=='ifms-family-evidence.csv'
    visit('/policy');expect(page.locator('main h1')).to_have_text('Education & neighborhood evidence');expect(page.locator('main a[href="/schools"]')).to_be_visible();expect(page.locator('#issue-metric')).to_be_visible();page.locator('#issue-metric').select_option('child_injured');expect(page.locator('.issue-table thead')).to_contain_text('Injured pedestrians aged 5–11');
    for route in ['/methodology','/status','/about','/team','/policy','/help','/privacy','/trends']:visit(route)
    for width in (320,390,768,1024,1440):
        page.set_viewport_size({'width':width,'height':844});visit('/');assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2'),f'Horizontal overflow at {width}px'
        visit('/schools?sort=family_match');expect(page.locator('#results')).to_contain_text('schools found');assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2'),f'Search overflow at {width}px'
        if width in (320,390,768,1024):expect(page.locator('#nav-toggle')).to_be_visible();page.locator('#nav-toggle').click();expect(page.locator('#navlinks')).to_be_visible()
    page.emulate_media(reduced_motion='reduce');visit('/')
    check_reduced_motion_home(page)
    assert not errors,errors
    if a.screenshots:
        from pathlib import Path
        folder=Path(a.screenshots);folder.mkdir(parents=True,exist_ok=True)
        for route in ['/','/schools','/research','/map','/policy']:
            visit(route);page.screenshot(path=str(folder/((route.strip('/') or 'home')+'.png')),full_page=True)
    assert not errors,errors
    browser.close();print(f'Browser acceptance passed ({mode}): dynamic search, compare, profile, research, export, map, navigation, responsive widths.')
