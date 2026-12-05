"""Real UI smoke test against existing registered data; no fixture library writes."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

artifacts=Path('artifacts'); artifacts.mkdir(exist_ok=True)
with sync_playwright() as runtime:
    browser=runtime.chromium.launch(headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1000})
    errors=[]
    page.on('pageerror', lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:5174',wait_until='networkidle')
    page.get_by_role('heading',name='Library',exact=True).wait_for()
    page.get_by_role('button',name='AI Engineering',exact=False).filter(has=page.locator('strong')).first.click()
    page.locator('.pdf-page[data-rendered="true"]').wait_for(timeout=60000)
    assert page.locator('.textLayer span').count()>0
    page.get_by_label('Search library').fill('evaluation')
    page.get_by_role('button',name='Search',exact=True).click()
    page.locator('.hit').first.wait_for()
    page.locator('.hit').first.click()
    page.locator('.proof').wait_for()
    page.locator('.pdf-page[data-rendered="true"]').wait_for(timeout=60000)
    page.locator('.evidence-highlight').first.wait_for()
    page.wait_for_function('''() => { const c=document.querySelector('canvas'); if(!c||!c.width)return false; const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; let dark=0;for(let i=0;i<d.length;i+=16){if(d[i]<100&&d[i+3]>0)dark++;}return dark>100;}''',timeout=60000)
    assert 'VERIFIED ORIGINAL' in page.locator('.proof').inner_text()
    page.screenshot(path=str(artifacts/'library-desktop.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    page.screenshot(path=str(artifacts/'library-mobile.png'),full_page=True)
    assert not errors, errors
    print(json.dumps({'browser':'chromium','document_opened':True,'search_and_original_evidence':True,'javascript_errors':errors,'screenshots':2}))
    browser.close()
