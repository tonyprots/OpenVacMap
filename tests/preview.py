"""Walk through the read-only UI in two engines without a live connection."""
import json
import runpy
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sweep = Path(__file__).with_name('layout.js').read_text()
result = {}
flows = runpy.run_path(str(root/'tests/flows.py'))
connected = {}
keyboard = '--keyboard' in sys.argv[1:]


def activate(page, action):
    button = flows["control"](page, action)
    if keyboard:
        button.focus()
        button.press("Space")
    else:
        button.click()


def welcome_checks(page, engine, label, native):
    for width,height in [(1320,828),(1050,692),(360,780),(430,900)]:
        page.set_viewport_size(dict(width=width,height=height))
        flows["expect_start"](page, native=native)
        view = page.evaluate(sweep)
        connected[f'{engine}-{label}-{width}'] = view
        assert view['favicon']=='ok'
        assert page.evaluate("""() => [...document.querySelectorAll('#content, .welcome-card, .welcome-card *')]
          .every(e => !e.offsetWidth || e.scrollWidth<=e.clientWidth+1)""")
        if native:
            assert page.evaluate("window.testCalls")==[]
        if engine=='webkit' and width>=1050:
            page.screenshot(path=root/f'drafts/{label}-{width}.png')


with sync_playwright() as pw:
    for engine in [arg for arg in sys.argv[1:] if arg != "--keyboard"] or ('webkit','chromium'):
        browser = getattr(pw, engine).launch(headless=True)
        page = browser.new_page(reduced_motion="reduce")
        page.set_default_timeout(3700)
        errors=[]
        page.on("pageerror",lambda e: errors.append((str(e),e.stack)))
        page.on("console",lambda msg: errors.append((msg.text,msg.location)) if msg.type=='error' else None)
        page.on("request",lambda req: errors.append(req.url[:25]) if req.url.startswith(('http:', 'https:')) else None)
        page.goto((root/'ui/index.html').as_uri())
        welcome_checks(page,engine,'start',False)
        activate(page,'openDemo')
        print(engine,errors,flush=True)
        for width,height in [(1320,828),(1050,692),(1440,900),(360,780),(430,900)]:
            page.set_viewport_size(dict(width=width,height=height))
            for section in ('map','history','care','shield'):
                activate(page, f'tab:{section}')
                page.wait_for_timeout(80)
                assert page.locator("main h1").count()==1
                entry=page.evaluate(sweep)
                entry['sizes']=page.evaluate("""() => [...new Set([...document.querySelectorAll('body *')].filter(e => e.offsetParent && [...e.childNodes].some(n => n.nodeType===3 && n.textContent.trim())).map(e=>getComputedStyle(e).fontSize))]""")
                entry["clipped"]=page.evaluate("""() => [...document.querySelectorAll('button,h1,h2,h3,p,.metric,.maphead,.account,.actions,.device,.connection')].filter(e=>e.offsetWidth&&e.scrollWidth>e.clientWidth+1).map(e=>e.className+':'+e.textContent.slice(0,20))""")
                assert page.evaluate("""() => (new DOMParser()).parseFromString(decodeURIComponent(document.querySelector('link[rel=icon]').href.split(',')[1]),'image/svg+xml').documentElement.nodeName==='svg' """)
                if entry['overflow'] or entry['contrast'] or entry['gaps'] or entry['clipped']:
                    print(width,section,entry['overflow'],entry['contrast'][:2],entry['gaps'][:4],entry['clipped'],flush=True)
                result[f'{engine}-{width}-{section}']=entry
                if engine=='webkit' and (width==1320 or section=='map' and width!=1440):
                    page.screenshot(path=root/f'drafts/{section}-{width}.png')
        print('Errors',errors)
        assert not errors
        account = browser.new_page(viewport={"width":1160,"height":750},offline=True)
        account.on("pageerror",lambda e: errors.append(str(e)))
        account.add_init_script(script=flows["MOCK"])
        account.goto((root/'ui/index.html').as_uri())
        welcome_checks(account,engine,'login',True)
        account.set_viewport_size(dict(width=1160,height=750))
        for action in ('connect','cancel','login','select:0','tab:shield','devices','select:0','selectLocal:0','tab:shield'):
            if action=='devices':
                account.evaluate("window.selectError='RR-STATUS-WAIT · Связь с сервером есть, но получить состояние робота не удалось. Повторите выбор или подключитесь по IP.'")
            activate(account,action)
            if account.evaluate("!!window.selectError"):
                action = 'ip-'+action
            account.wait_for_timeout(170)
            view = account.evaluate(sweep)
            connected[f'{engine}-{action}'] = view
            assert account.evaluate("""() => [...document.querySelectorAll('dialog[open] button, dialog[open] p, .empty, .actions,.account-row')].every(e=>!e.offsetWidth||e.scrollWidth<=e.clientWidth+1)""")
            if engine == 'webkit':
                account.screenshot(path=root/f'drafts/s8-{action.replace(":","-")}.png')
            if view['gaps'] or view['overflow'] or view['contrast']:
                print(engine,action,view['gaps'],view['overflow'],view['contrast'])
        assert not errors
        browser.close()
(root/'drafts/preview.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
(root/'drafts/preview-connected.json').write_text(json.dumps(connected,ensure_ascii=False,indent=2))
assert all(not any(view[k] for k in ('gaps','overflow','contrast')) for view in connected.values())
