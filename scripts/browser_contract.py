"""Shared homepage and reduced-motion checks for native and offline Chromium."""

def check_shared_home(page):
    from playwright.sync_api import expect
    expect(page.locator('.focus-hero')).to_be_visible()
    expect(page.locator('#home-search')).to_be_visible()
    expect(page.locator('.shared-workflow')).to_have_count(1)
    expect(page.locator('.focus-trust')).to_have_css('display', 'grid')
    expect(page.locator('.workflow-step')).to_have_count(3)
    expect(page.locator('.release-ribbon')).to_be_visible()
    expect(page.locator('.ribbon-metric').first).to_contain_text('School records')
    expect(page.locator('.ribbon-metric strong').first).not_to_be_empty()
    assert page.locator('.workflow-step').first.evaluate("el=>getComputedStyle(el).borderTopColor") != page.locator('.workflow-step').nth(1).evaluate("el=>getComputedStyle(el).borderTopColor"), 'Workflow categories must remain visually distinct'
    # Verify contrast against the actual opaque surface rather than a theme-specific RGB literal.
    contrast = r"""(el, ancestor) => {
        const rgb = c => c.match(/[\d.]+/g).slice(0,3).map(Number);
        const lum = c => rgb(c).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
        const a=lum(getComputedStyle(el).color),b=lum(getComputedStyle(el.closest(ancestor)).backgroundColor);
        return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    }"""
    assert page.locator('footer p').evaluate(contrast, 'footer') >= 4.5, 'Footer contrast regression'
    assert page.locator('.brand').evaluate(contrast, '.header') >= 4.5, 'Masthead contrast regression'
    assert 'Georgia' in page.locator('.focus-hero h1').evaluate('el=>getComputedStyle(el).fontFamily')
    assert page.locator('.focus-hero').evaluate('el=>Math.abs(el.getBoundingClientRect().width-document.documentElement.clientWidth)<=2'), 'Hero must be full width'
    for key, route in (('discover', '/decision'), ('compare', '/compare'), ('evidence', '/policy')):
        link = page.locator(f'[data-workflow="{key}"]')
        expect(link).to_be_visible()
        expect(link).to_have_attribute('href', route)
    expect(page.locator('.focus-path, .parent-path, .public-path')).to_have_count(0)
    expect(page.locator('#navlinks a[href="/schools"]')).to_have_text('Explore schools')
    expect(page.locator('#navlinks a[href="/policy"]')).to_have_text('Evidence')
    for phrase in ('Choose your workspace', 'Parent decision matrix', 'Government evidence dashboard', 'Two audiences'):
        expect(page.locator('main')).not_to_contain_text(phrase)

def check_reduced_motion_home(page):
    from playwright.sync_api import expect
    assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches"), 'Reduced-motion emulation must be active'
    check_shared_home(page)
    expect(page.locator('main')).to_have_css('animation-name', 'none')
    button = page.locator('[data-explain]')
    button.click()
    expect(page.locator('#evidence-dialog')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#evidence-dialog')).not_to_be_visible()
    expect(button).to_be_focused()
