"""Exercise demo mode and the mock native bridge with networking disabled."""
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

INDEX = Path(__file__).resolve().parents[1] / "ui" / "index.html"
MOCK = r"""
(() => {
  const snapshot = {
    ok:true, model:'roborock.vacuum.a51', title:'Roborock S8', state:'charging', floor:2, battery:93,
    rooms:[{id:16,name:'<b id="not-a-tag">Зал</b>'},{id:18,name:'Кабинет'}],
    fan:102, water:201, area:0, seconds:0, local:true, errorCode:0,
    firmware:'<em id="not-firmware">1.2</em>'
  }
  window.testCalls = []
  window.snapshot = snapshot
  // Two rooms and an unassigned center strip. V1 stores segment IDs in the high bits.
  const width=140, height=100
  const cells=Uint8Array.from({length:width*height},(_,i)=>{
    const x=i%width
    return x<60 ? (16<<3)|7 : x<80 ? 7 : (18<<3)|7
  })
  window.testMapId='a'.repeat(32)
  window.testScene={width,height,cells:btoa(String.fromCharCode(...cells)),
    bot:[14,21],dock:[12,6],paths:[],walls:[],forbidden:[],dry:[]}
  window.robots = [
    {model:'roborock.vacuum.a51',index:0,name:'<i id="not-device">Тестовый S8</i>',title:'Roborock S8',supported:true,reason:''},
    {model:'roborock.vacuum.a27',index:1,name:'Несовместимый робот',title:'Roborock',supported:false,reason:'Другая модель'},
    {model:'roborock.vacuum.a15',index:2,name:'Тестовый S7',title:'Roborock S7',supported:true,reason:''}
  ]
  for(const d of robots)Object.assign(d,{protocol:"v1",vacuum:true})
  const postMessage = async request => {
    if(request.op==='language'){
      if(request.value)window.testLanguage=request.value
      return {ok:true,language:window.testLanguage||'ru'}
    }
    if(request.op==='viewport'){
      window.viewport={...request}
      return {ok:true}
    }
    window.testCalls.push(JSON.parse(JSON.stringify(request)))
    switch (request.op) {
      case 'login':
      case 'restore':
      case 'devices':
        if(window.holdLogin)await new Promise(resolve=>{window.finishLogin=resolve})
        if(window.loginError)return {ok:false,error:'RR-MQTT-PORT · Roborock вернул некорректный номер порта. Подключение отменено.'}
        return {ok:true,complete:true,devices:window.list??window.robots,warning:window.warning}
      case 'forgetLogin':
        return window.forgetError?{ok:false,message:'RR-VAULT · Отказ'}:{ok:true,message:'Запись удалена'}
      case 'map':
        if (window.holdMap) await new Promise(resolve=>{window.finishMap=resolve})
        return {ok:true, floor:snapshot.floor, mapId:window.testMapId,
          png:'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+s33sAAAAASUVORK5CYII=',
          scene:JSON.parse(JSON.stringify(window.testScene))
        }
      case 'selectLocal':
      case 'select':
        if (request.op==='selectLocal' && window.localError) return {ok:false,error:window.localError}
        if (request.op==='select' && window.selectError) return {ok:false,error:window.selectError}
        if (window.failSelect) return {ok:false, error:'RR-WAIT · Проверка соединения'}
        if (window.badRobot) return {...snapshot,model:'roborock.vacuum.a27'}
        snapshot.direct=request.op==='selectLocal'
        if(snapshot.direct)snapshot.local=true
        snapshot.title=window.robots[request.index].title
        snapshot.model=window.robots[request.index].model
      case 'status': {
        const hardware={protocol:'v1',knownModel:true,settings:true,presets:true,history:true,maintenance:true,
          map:!snapshot.direct&&snapshot.floor!==null,roomCleaning:true,...modelCatalog[snapshot.model],...snapshot.hardware}
        return JSON.parse(JSON.stringify({...snapshot,hardware}))
      }
      case 'setFan': snapshot.fan=request.value;return {ok:true}
      case 'enable':
      case 'enableRemote':
      case 'disable':
      case 'disconnect': return {ok:true}
      case 'start': return {ok:false,error:'Тестовый отказ'}
      default: return {ok:false,error:'Неожиданный запрос'}
    }
  }
  Object.defineProperty(window, 'webkit', {configurable:true,value:{messageHandlers:{openvacmap:{postMessage}}}})
})()
"""


def control(page, key):
    return page.locator(f'button[data-act="{key}"]')


def click(page, *keys):
    for key in keys:
        control(page, key).click()


def pressed(page, key, value=True):
    expect(control(page, key)).to_have_attribute("aria-pressed", str(value).lower())


def expect_no_panel(page):
    expect(page.locator("#content h1")).to_have_count(1)
    expect(page.locator("#head nav, #panel, #art, .metric, [data-room], .bars, .parts")).to_have_count(0)
    for text in ("Деморежим","Моя квартира","Симулятор S8","Идёт уборка","Гостиная"):
        assert text not in page.content(), text


def expect_start(page, native=True):
    expect_no_panel(page)
    expect(page.locator("#content h1")).to_have_text("OpenVacMap")
    expect(control(page, "openDemo")).to_be_enabled()
    expect(control(page, "connect")).to_be_enabled()
    for key in ("login", "restore"):
        expect(control(page, key)).to_have_count(1 if native else 0)


def demo(page):
    page.locator("select[data-language]").select_option("ru")
    click(page, "openDemo")
    expect(page.locator("#head")).to_contain_text("Деморежим")
    expect(page.locator("#panel")).to_contain_text("Roborock S8")
    click(page, "pause")
    expect(page.locator("#panel")).to_contain_text("На паузе")
    click(page, "resume")
    expect(page.locator("#panel")).to_contain_text("Идёт уборка")
    click(page, "stop", "view:2d")
    pressed(page, "view:2d")
    page.locator("#art [data-room='17'] text").click()
    pressed(page, "room:17")
    click(page, "passes:2")
    pressed(page, "room:17")
    pressed(page, "passes:2")
    click(page, "start")
    expect(control(page, "pause")).to_be_enabled()
    click(page, "pause", "layers", "labels", "path")
    pressed(page, "labels", False)
    pressed(page, "path", False)
    click(page, "cancel")
    expect(page.locator("#art text")).to_have_count(0)
    click(page, "layers", "labels", "path", "cancel", "view:3d")
    expect(page.locator("#art text")).to_have_count(5)
    expect(control(page, "minus")).to_be_disabled()
    click(page, "plus")
    expect(control(page, "minus")).to_be_enabled()
    expect(control(page, "plus")).to_be_enabled()
    click(page, "center")
    expect(control(page, "minus")).to_be_disabled()
    click(page, "fan", "fan:108")
    expect(control(page, "fan")).to_contain_text("Макс+")
    click(page, "fan", "fan:103", "water", "water:203")
    expect(control(page, "fan")).to_contain_text("Турбо")
    expect(control(page, "water")).to_contain_text("Интенсивная")
    click(page, "tab:history", "chart:seconds")
    pressed(page, "chart:seconds")
    expect(page.locator(".run-items .run-link").first).to_contain_text("Прервана")
    click(page, "tab:care")
    expect(page.locator("main")).to_contain_text("Основная щётка")
    click(page, "tab:shield", "tab:map", "exitDemo")
    expect_start(page, native=False)
    click(page, "connect")
    expect(page.locator("#modal")).to_contain_text("В браузере")
    click(page, "cancel")


def no_demo_during_login(page):
    """Open the demo explicitly. Hide it before sign-in and keep it hidden when locked."""
    click(page, "connect")
    expect(page.locator("#modal")).to_contain_text("О подключении")
    click(page, "forgetLogin")
    expect(page.locator("#notice")).to_contain_text("Запись удалена")
    click(page, "openDemo", "tab:shield", "openDevices")
    expect_start(page)
    assert page.evaluate("testCalls.map(r=>r.op)")==["forgetLogin"]
    page.evaluate("window.holdLogin=true")
    click(page, "restore")
    page.wait_for_function("() => typeof finishLogin==='function'")
    expect_no_panel(page)
    expect(control(page, "openDemo")).to_have_count(0)
    page.evaluate("() => {window.sessionClosed();window.finishLogin()}")
    expect_start(page)
    expect(page.locator("#modal")).to_be_hidden()
    page.evaluate("window.holdLogin=false")
    click(page, "login")
    expect_no_panel(page)
    page.keyboard.press("Escape")
    expect(page.locator("#content h1")).to_have_text("Вы вошли")
    expect(control(page, "openDemo")).to_have_count(0)
    expect(control(page, "forgetLogin")).to_be_enabled()
    click(page, "endSession")
    expect_start(page)
    click(page, "openDemo")
    page.evaluate("window.sessionClosed()")
    expect_start(page)
    assert page.evaluate("testCalls.map(r=>r.op)")==["forgetLogin","restore","login","disconnect"]


def login_error(page):
    """Keep the failure reason visible and retry sign-in only on request."""
    page.evaluate("window.loginError=true")
    click(page, "login")
    expect(page.locator("#content [role=alert]")).to_contain_text("RR-MQTT-PORT")
    expect_start(page)
    assert page.evaluate("testCalls.map(r=>r.op)") == ["login"]
    page.keyboard.press("Escape")
    page.evaluate("window.loginError=false")
    click(page, "login", "select:0")
    expect(page.locator("#head")).to_contain_text("Просмотр")


def account_recovery(page):
    """Refresh an empty list, close the dialog and retry without a new code."""
    page.evaluate("window.list=[]; window.warning='RR-DEMO · <b id=unsafe>текст</b>'")
    click(page, "login")
    expect(page.locator("#modal")).not_to_contain_text("нет устройств")
    expect(page.locator("#modal")).to_contain_text("без нового кода")
    expect(page.locator("#modal")).to_contain_text("RR-DEMO")
    expect(page.locator("#unsafe")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(control(page, "connect")).to_contain_text("Выбрать робота")
    page.evaluate("""window.list=[
      {index:1,supported:false,name:'Без модели',reason:'<em id=unsafe>Не определена</em>'},
      {index:2,supported:true,model:'__proto__',title:'<b id=unsafe>Модель</b>'},
      {index:3,supported:false,model:'roborock.vacuum.a70',name:'Устройство',title:'Roborock'}
    ]; window.warning=''""")
    click(page, "connect", "devices")
    expect(page.locator("#modal")).to_contain_text("Без модели")
    expect(page.locator("#modal")).to_contain_text("Не определена")
    expect(page.locator("#modal")).to_contain_text("roborock.vacuum.a70")
    expect(page.locator("#modal")).not_to_contain_text("__proto__")
    expect(page.locator("#unsafe, [data-act^='select:']")).to_have_count(0)
    page.evaluate("window.list=null;window.badRobot=true")
    click(page, "devices", "select:0")
    expect(page.locator("#selection-result")).to_contain_text("Проверить модель")
    page.evaluate("window.badRobot=false")
    click(page, "cancel", "connect", "select:0")
    expect(page.locator("#head")).to_contain_text("Просмотр")
    assert page.evaluate("testCalls.map(r=>r.op)") == ["login","devices","devices","select","select"]


def saved_login(page):
    """Sign in explicitly on the Mac, forget the local sign-in, sign out and sign in again."""
    page.evaluate("window.loginError=true")
    click(page, "restore")
    expect(page.locator("#content [role=alert]")).to_contain_text("RR-MQTT-PORT")
    page.evaluate("window.loginError=false;window.forgetError=true")
    click(page, "restore", "select:0", "tab:shield", "forgetLogin")
    expect(page.locator("#notice")).to_contain_text("RR-VAULT")
    page.evaluate("window.forgetError=false")
    click(page, "forgetLogin")
    expect(page.locator("#notice")).to_contain_text("Запись удалена")
    expect(page.locator("#head")).to_contain_text("Просмотр")
    click(page, "endSession", "login", "disconnect")
    expect(page.locator("#modal")).to_be_hidden()
    expect_start(page)
    assert page.evaluate("testCalls.map(r=>r.op)") == [
        "restore","restore","select","forgetLogin","forgetLogin","disconnect","login","disconnect"
    ]


def switch_devices(page):
    """Switching from S8 to S7 revokes control. Block unsupported codes."""
    page.evaluate("snapshot.fan=105;snapshot.water=204")
    click(page, "login", "select:0")
    expect(control(page, "enable")).to_have_count(0)
    expect(control(page, "fan")).to_contain_text("Выключена")
    expect(control(page, "water")).to_contain_text("По комнатам")
    click(page, "water")
    for code in (200,204):
        expect(control(page, f"water:{code}")).to_have_count(0)
    click(page, "cancel", "fan")
    for code in (105,106,107):
        expect(control(page, f"fan:{code}")).to_have_count(0)
    click(page, "fan:108")
    expect(control(page, "fan")).to_contain_text("Макс+")
    assert page.evaluate("testCalls.slice(0,4).map(r=>r.op)")==["login","select","enable","setFan"]
    page.evaluate("window.loginError=true")
    click(page, "tab:shield", "devices")
    expect(page.locator("#selection-result")).to_contain_text("RR-MQTT-PORT")
    expect_no_panel(page)
    expect(control(page, "relock")).to_have_count(0)
    expect(page.locator("#modal [data-act^='select:']")).to_have_count(0)
    page.evaluate("window.loginError=false;snapshot.fan=106")
    click(page, "devices", "select:2")
    expect(page.locator("#head")).to_contain_text("Просмотр")
    expect(page.locator("#panel")).to_contain_text("Roborock S7")
    expect(control(page, "fan")).to_contain_text("По комнатам")
    click(page, "fan")
    expect(control(page, "fan:108")).to_have_count(0)
    assert page.evaluate("testCalls.filter(r=>r.op==='setFan')")==[{"op":"setFan","value":108}]
    assert page.evaluate("testCalls.filter(r=>r.op==='login').length")==1


def direct_connection(page):
    """The IP fallback applies only to the selected robot. Only macOS sees the address."""
    page.evaluate("window.selectError='RR-ACCOUNT · Ошибка аккаунта'")
    click(page, "restore", "select:0")
    expect(page.locator("[data-act^='selectLocal:']")).to_have_count(0)
    page.evaluate("window.selectError='RR-MQTT-WAIT · Проверка соединения'")
    click(page, "select:2")
    expect(control(page, "selectLocal:2")).to_be_enabled()
    expect(control(page, "selectLocal:0")).to_have_count(0)
    page.evaluate("window.selectError='RR-STATUS-WAIT · <em id=unsafe>Робот не ответил</em>'")
    click(page, "select:0")
    expect(control(page, "selectLocal:2")).to_have_count(0)
    expect(control(page, "selectLocal:0")).to_contain_text("Подключить по IP")
    expect(page.locator("#unsafe, #not-device, #modal input")).to_have_count(0)
    page.evaluate("window.localError='Отменено в macOS'")
    click(page, "selectLocal:0")
    expect(page.locator("#selection-result")).to_contain_text("Отменено в macOS")
    expect(control(page, "selectLocal:0")).to_be_enabled()
    page.evaluate("window.localError=''; window.selectError='RR-LOCAL-WAIT · Повторите попытку'")
    click(page, "select:0", "cancel", "connect", "selectLocal:0")
    expect(page.locator("#head")).to_contain_text("Просмотр")
    expect(page.locator("#art")).to_contain_text("Подключение по IP")
    expect(page.locator("#art")).to_contain_text("Сменить робота")
    pressed(page, "scope:all")
    expect(control(page, "start")).to_be_enabled()
    click(page, "status", "scope:rooms", "room:18")
    pressed(page, "room:18")
    for key in ("mapNow", "layers", "autoMap", "scope:zone"):
        expect(control(page, key)).to_have_count(0)
    click(page, "tab:shield")
    expect(control(page, "enableRemote")).to_have_count(0)
    click(page, "enable", "tab:map")
    expect(control(page, "start")).to_be_enabled()
    page.evaluate("window.selectError='';snapshot.local=false")
    click(page, "tab:shield", "devices")
    expect(page.locator("[data-act^='selectLocal:']")).to_have_count(0)
    click(page, "select:0")
    expect(page.locator("#head")).to_contain_text("Просмотр")
    expect(control(page, "mapNow")).to_be_enabled()
    pressed(page, "scope:all")
    click(page, "scope:rooms")
    pressed(page, "room:18", False)
    page.evaluate("snapshot.local=true")
    click(page, "status")
    expect(control(page, "enable")).to_have_count(0)
    expect(control(page, "mapNow")).to_be_enabled()
    click(page, "tab:shield")
    expect(control(page, "enable")).to_be_enabled()
    expect(control(page, "enableRemote")).to_be_enabled()
    calls = page.evaluate("window.testCalls")
    assert [r for r in calls if r["op"] == "selectLocal"] == [{"op":"selectLocal", "index":0}]*2
    assert not any(r["op"] in {"map", "enableRemote", "login", "start"} for r in calls)
    assert calls.count({"op":"restore"})==1


def delayed_response(page):
    """A late map response cannot bring private data back on screen after sign-out."""
    click(page, "login", "select:0")
    page.evaluate("window.holdMap=true")
    click(page, "mapNow")
    page.wait_for_function("() => typeof finishMap === 'function'")
    page.evaluate("() => {window.sessionClosed(); window.finishMap()}")
    expect_start(page)
    assert not any(word in page.content() for word in ("Кабинет", "not-a-tag", "Тестовый S7", "Тестовый S8"))
    assert page.evaluate("testCalls.map(r=>r.op)") == ["login", "select", "map"]


def revoke_during_read(page):
    """A pending map request must neither delay revocation nor restore control."""
    click(page, "login")
    page.evaluate("window.failSelect=true")
    click(page, "select:0")
    expect(page.locator("#selection-result")).to_contain_text("Проверка соединения")
    expect_no_panel(page)
    page.evaluate("window.failSelect=false")
    click(page, "select:0", "tab:shield", "enable", "tab:map")
    pressed(page, "scope:all")
    expect(control(page, "start")).to_be_enabled()
    page.evaluate("window.holdMap=true")
    click(page, "mapNow")
    page.wait_for_function("() => typeof finishMap === 'function'")
    click(page, "relock")
    expect(control(page, "relock")).to_have_count(0)
    page.evaluate("window.finishMap()")
    expect(page.locator("#head")).to_contain_text("Просмотр")
    expect(control(page, "start")).to_be_enabled()
    expect(control(page, "enable")).to_have_count(0)
    click(page, "tab:shield")
    expect(control(page, "enable")).to_be_enabled()
    assert page.evaluate("testCalls.map(r=>r.op)") == ["login","select","select","enable","map","disable"]


def cloud_opt_in(page):
    """Without a local connection, require separate authorization on the security screen."""
    page.evaluate("window.snapshot.local=false")
    click(page, "login", "select:0", "start")
    expect(page.locator("#modal")).to_be_hidden()
    expect(page.locator("#notice")).to_contain_text("Команда не отправлена")
    assert page.evaluate("testCalls.map(r=>r.op)") == ["login", "select", "status"]
    click(page, "tab:shield")
    expect(control(page, "tab:shield")).to_have_attribute("aria-current", "page")
    click(page, "enableRemote", "tab:map", "scope:rooms", "room:18")
    expect(control(page, "start")).to_be_enabled()
    expect(page.locator("main")).to_contain_text("Разрешено управление через интернет")
    click(page, "relock")
    expect(control(page, "start")).to_be_enabled()
    expect(control(page, "relock")).to_have_count(0)
    assert page.evaluate("testCalls.map(r=>r.op)") == ["login","select","status","enableRemote","disable"]


def simulated_device(page):
    def logs():
        return page.evaluate("window.testCalls")

    click(page, "login")
    expect(control(page, "select:1")).to_have_count(0)
    expect(page.locator("#modal")).to_contain_text("Несовместимый робот")
    expect(page.locator("#not-device")).to_have_count(0)
    click(page, "select:0")
    expect(page.locator("#head")).to_contain_text("Просмотр")
    pressed(page, "scope:all")
    expect(control(page, "enable")).to_have_count(0)
    for key in ("start", "fan", "water", "locate"):
        expect(control(page, key)).to_be_visible()
        expect(control(page, key)).to_be_enabled()
    assert logs() == [{"op":"login"}, {"op":"select", "index":0}]
    click(page, "mapNow")
    expect(page.locator("#art [data-room='16'] text")).to_have_count(1)
    page.locator("#art [data-room='16'] text").click()
    expect(control(page, "room:16")).to_contain_text('<b id="not-a-tag">Зал</b>')
    expect(page.locator("#not-a-tag")).to_have_count(0)
    click(page, "passes:2")
    assert [r["op"] for r in logs()] == ["login", "select", "map"]
    click(page, "start")
    expect(page.locator("#notice")).to_contain_text("Тестовый отказ")
    assert [r["op"] for r in logs()[:5]] == ["login", "select", "map", "enable", "start"]
    expect(control(page, "start")).to_be_disabled()
    # Allow a status check after failure. Never retry a movement command.
    page.wait_for_function("() => testCalls.some(r => r.op==='status')")
    assert [r for r in logs() if r["op"]=="start"] == [
        {"op":"start","scope":"rooms","rooms":[16],"floor":2,"passes":2}
    ]
    click(page, "scope:all", "scope:rooms", "room:18")
    pressed(page, "room:18")
    click(page, "room:18")
    pressed(page, "scope:rooms")
    pressed(page, "room:18", False)
    expect(control(page, "start")).to_be_disabled()
    click(page, "room:18")
    page.evaluate("window.snapshot.rooms=[]")
    click(page, "status")
    pressed(page, "scope:rooms")
    expect(control(page, "room:18")).to_have_count(0)
    expect(control(page, "start")).to_be_disabled()
    expect(page.locator("#art [data-room]")).to_have_count(0)
    page.evaluate("window.snapshot.rooms=[{id:18,name:'Кабинет'}]")
    click(page, "status", "tab:shield")
    expect(page.locator("#not-firmware")).to_have_count(0)
    click(page, "relock")
    expect(control(page, "enable")).to_be_enabled()
    click(page, "tab:map", "scope:rooms", "room:18", "fan")
    expect(page.locator("#modal")).to_be_visible()
    page.evaluate("window.sessionClosed()")
    expect_start(page)
    expect(page.locator("#modal")).to_be_hidden()
    assert not any(word in page.content() for word in ("Кабинет","Тестовый S7","Тестовый S8"))
    assert [r["op"] for r in logs()].count("start") == 1
    assert all(r["op"] in {"login","select","map","enable","start","status","disable"} for r in logs())


def check(browser, scenario):
    network, errors = [], []
    context = browser.new_context(viewport={"width":1320,"height":830},offline=True)
    try:
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda r: network.append(r.url) if urlsplit(r.url).scheme not in {"file","data","blob"} else None)
        page.on("websocket", lambda socket: network.append(socket.url))
        if scenario is not demo:
            page.add_init_script(script=MOCK)
        page.goto(INDEX.as_uri(),wait_until="load")
        expect_start(page, native=scenario is not demo)
        if scenario is not demo:
            assert page.evaluate("window.testCalls")==[], "Обращение к нативному каналу при запуске"
        scenario(page)
        assert not errors, errors
        assert not network, "Веб-интерфейс пытался обратиться к сети"
        print(f"{browser.browser_type.name} · {scenario.__name__} · no errors or network requests")
    finally:
        context.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        for engine in sys.argv[1:] or ["webkit", "chromium"]:
            with getattr(pw, engine).launch(headless=True) as browser:
                check(browser, demo)
                check(browser, no_demo_during_login)
                check(browser, login_error)
                check(browser, account_recovery)
                check(browser, saved_login)
                check(browser, switch_devices)
                check(browser, direct_connection)
                check(browser, delayed_response)
                check(browser, revoke_during_read)
                check(browser, cloud_opt_in)
                check(browser, simulated_device)
