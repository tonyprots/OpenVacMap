"""Test command forms, permission revocation, errors and screenshots offline with a simulator."""
from pathlib import Path
import runpy
import sys
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
flows = runpy.run_path(str(root / "tests/flows.py"))
sweep = Path(__file__).with_name('layout.js').read_text()
control = flows['control']


def inspect(page, name, engine):
    page.wait_for_timeout(170)
    view = page.evaluate(sweep)
    assert view['favicon'] == 'ok'
    assert page.evaluate("""() => new DOMParser().parseFromString(decodeURIComponent(
        document.querySelector('link[rel=icon]').href.split(',')[1]),'image/svg+xml').documentElement.nodeName==='svg'""")
    issues = [view[k] for k in ('overflow', 'contrast', 'gaps')]
    if name:
        page.screenshot(path=root/f'drafts/cmd-{engine}-{name}.png')
    assert not any(issues), (name, issues)


def run(browser, engine, *, keyboard=False):
    errors=[]
    page=browser.new_page(viewport=dict(width=1320,height=828),offline=True,reduced_motion="reduce")
    page.set_default_timeout(3700)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: errors.append("сеть") if r.url.startswith(("http:", "https:")) else None)
    page.add_init_script(script=flows["MOCK"])
    page.goto((root/'ui/index.html').as_uri())
    page.evaluate(runpy.run_path(str(root/'tests/interactive.py'))['FLAT'])
    page.evaluate("""() => {
      snapshot.hardware={docked:true,mopRoute:300}
      const bridge=window.webkit.messageHandlers.openvacmap, original=bridge.postMessage
      bridge.postMessage=async data=>{
        if(data.op==='capabilities'){
          testCalls.push(data)
          return {ok:true,classicModes:true,mopRoutes:[300,301],features:['is_carpet_supported','is_set_child_supported',
            'is_order_segment_clean_supported','is_support_floor_edit','is_multi_floor_supported','is_right_brush_stretch_supported']}
        }
        if(!['readCommand','writeCommand','goTo'].includes(data.op))return original(data)
        testCalls.push(data)
        if(window.failRead)return {ok:false,error:'Проверка <img id=bad>'}
        if(window.decline)return {ok:false,cancelled:true}
        if(data.op!=='readCommand')return {ok:true}
        if(data.name==='GET_CUSTOMIZE_CLEAN_MODE')return {ok:true,details:{'Комната 18':'Турбо · Низкая · Обычный'}}
        if(data.name==='GET_DND_TIMER')return {ok:true,details:{'Режим':'Вкл.','Начало':'22:00','Конец':'08:00'}}
        if(data.name==='GET_TIMER')return {ok:true,details:{'735':'1. 09:00 · По будням · вкл.'}}
        if(data.name==='get_scenes')return {ok:true,details:{'164':'1. <b id=bad>Кухня</b>'}}
        return {ok:true,details:{'Громкость':'76 %'}}
      }
    }""")

    def click(*keys):
        for key in keys:
            button=control(page.locator("dialog[open]") if page.locator("dialog[open]").count() else page,key)
            if keyboard:
                expect(button).to_be_enabled()
                button.focus()
                expect(button).to_be_focused()
                button.press("Space")
            else:
                button.click()

    click("restore","select:0","mapNow")
    calls="testCalls.filter(r=>r.op.endsWith('Command'))"
    writes="testCalls.filter(r=>r.op==='writeCommand')"
    assert not page.evaluate(calls)
    assert page.evaluate("validSettings()&&Object.keys(tabs).length===4&& !('SET_RIGHT_BRUSH_STRETCH_STATUS' in commandCatalog)")
    page.evaluate("openvacmapMenu('5')")
    assert page.evaluate("tab==='map'")
    expect(page.locator("nav")).not_to_contain_text("Команды")
    for width in (360,430,1050,1320):
        page.set_viewport_size(dict(width=width,height=828))
        inspect(page,str(width),engine)
    click('pane:clean')
    expect(control(page,'pref:deep')).to_have_count(0)
    expect(control(page,'pref:boost')).to_be_visible()
    expect(control(page,'cmd:SET_MOP_MODE')).to_be_visible()
    expect(page.locator('#modal')).not_to_contain_text('боковой щётки')
    inspect(page,'clean',engine)
    expect(control(page,'pickMode:2')).to_have_attribute('aria-pressed','true')
    click('pickMode:1')
    expect(control(page,'sendCmd:SET_CLEAN_MOTOR_MODE')).to_be_visible()
    click('pickMode:2')
    expect(control(page,'sendCmd:SET_CLEAN_MOTOR_MODE')).to_be_hidden()
    assert not page.evaluate(writes)
    click('cmd:SET_MOP_MODE')
    assert page.locator('[name=route] option').count()==3
    click('cancel','pane:robot')
    expect(control(page,'pane:base')).to_have_count(0)
    expect(control(page,'pref:light')).to_have_count(0)
    expect(control(page,'pref:lock')).to_be_visible()
    inspect(page,'robot',engine)
    click('pref:volume')
    expect(page.locator('.cmd-form output')).to_contain_text('76 %')
    page.locator('.cmd-form input').fill('40')
    page.evaluate('window.decline=true')
    click('sendCmd:CHANGE_SOUND_VOLUME')
    expect(page.locator('.cmd-form')).to_be_visible()
    assert page.evaluate(writes+'[0]')==dict(op='writeCommand',name='CHANGE_SOUND_VOLUME',args={'value':40})
    page.evaluate('window.decline=false')
    click('pane:robot','pref:quiet')
    expect(page.locator('[name=start_hour]')).to_have_value('22:00')
    page.locator('[name=start_hour]').fill("22:30")
    page.locator('[name=end_hour]').fill("07:15")
    inspect(page,'dnd',engine)
    click('sendCmd:SET_DND_TIMER')
    assert page.evaluate(writes+'.at(-1).args')==dict(start_hour=22,start_minute=30,end_hour=7,end_minute=15)
    click('cancel','scope:rooms','room:18','pane:rooms','pref:custom')
    expect(page.locator('.cmd-result')).to_contain_text("Спальня")
    click('cmd:SET_CUSTOMIZE_CLEAN_MODE')
    expect(page.locator('[name=room]')).to_have_value("18")
    for key,value in dict(fan=103,water=202,route=300).items():
        page.select_option(f'.cmd-form [name={key}]',str(value))
    inspect(page,'room',engine)
    click('sendCmd:SET_CUSTOMIZE_CLEAN_MODE')
    assert page.evaluate(writes+'.at(-1).args')==dict(room=18,fan=103,water=202,route=300,floor=2)
    click('cancel','profiles','pane:scenes')
    expect(page.locator('#bad')).to_have_count(0)
    click('pickScene:164')
    expect(page.locator('.cmd-form')).to_have_count(0)
    expect(control(page,'connectionOptions')).to_be_visible()
    click('cancel','pane:timers')
    expect(control(page,'pickTimer:735')).to_contain_text('По будням')
    inspect(page,'timers',engine)
    click('pickTimer:735','cmd:UPD_TIMER')
    page.select_option('.cmd-form [name=enabled]',"0")
    click('sendCmd:UPD_TIMER')
    assert page.evaluate(writes+'.at(-1).args')==dict(choice=735,enabled=0)
    click('cmd:SET_TIMER')
    page.select_option('[name=days]','8')
    page.locator('[name=hour]').fill('11:05')
    click('sendCmd:SET_TIMER')
    assert page.evaluate(writes+'.at(-1).args')==dict(days=8,hour=11,minute=5)
    click('cancel','layers','pane:maps','cmd:NAME_MULTI_MAP')
    page.locator('.cmd-form [name=title]').fill('Home-1')
    click('sendCmd:NAME_MULTI_MAP')
    assert page.evaluate(writes+'.at(-1).args')==dict(floor=2,title='Home-1')
    click('cancel','pane:robot')
    page.evaluate('window.failRead=true')
    click('pref:volume')
    expect(page.locator('#bad')).to_have_count(0)
    expect(page.locator('#modal [role=alert]')).to_be_visible()
    click('cancel')
    page.evaluate('window.failRead=false')
    click('status','scope:zone')
    page.wait_for_function("tab==='map'&&scope==='zone'&&canZone()&&!busy")
    page.evaluate("zone=[10,20,45,65];stale=false;lastRead=now();draw()")
    click('goTo')
    assert page.evaluate("testCalls.at(-1).op==='goTo'&&testCalls.at(-1).passes===1")
    page.evaluate("snapshot.hardware={collect:true,docked:true}")
    click('status','pane:robot','pane:base')
    expect(control(page,'cmd:APP_START_COLLECT_DUST')).to_be_visible()
    expect(control(page,'pref:wash')).to_have_count(0)
    assert page.evaluate("testCalls.filter(r=>r.op==='capabilities').length") == 1
    click('cancel','pane:clean','pickMode:3','sendCmd:SET_CLEAN_MOTOR_MODE')
    assert page.evaluate(writes+'.at(-1).args')==dict(mode=3)
    page.evaluate("window.sessionClosed()")
    assert page.evaluate("!modal.open && !optionContext && !live && !capabilities && !mopRoutes.length")
    assert not errors, errors
    print(engine, "keyboard" if keyboard else "mouse", "Checked cleaning modes, schedules, the dock, permissions and sign-out.")


if __name__=="__main__":
    with sync_playwright() as pw:
        for engine in [arg for arg in sys.argv[1:] if arg != "--keyboard"] or ("chromium","webkit"):
            with getattr(pw, engine).launch(headless=True) as browser:
                run(browser, engine, keyboard="--keyboard" in sys.argv[1:])
