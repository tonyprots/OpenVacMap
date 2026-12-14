"""Test notifications in an offline UI without access to macOS."""
import runpy
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
flows = runpy.run_path(str(ROOT / "tests/flows.py"))
click, control = flows["click"], flows["control"]


def alerts(page):
    button = control(page, "alerts")
    click(page, "openDemo", "tab:shield")
    expect(button).to_have_count(0)
    click(page, "exitDemo")
    page.evaluate("""() => {
        const channel=window.webkit.messageHandlers.openvacmap, original=channel.postMessage
        window.alertRequests=[]
        window.alertAnswer='denied'
        const preferences={}
        channel.postMessage=async data=>{
            if(data.op==='alerts'){
                alertRequests.push(data)
                const model=snapshot.model
                if(alertAnswer==='hold')await new Promise(resolve=>{window.releaseAlerts=resolve})
                if(alertAnswer==='fail')throw Error('test')
                const alerts=preferences[model]=data.value?alertAnswer:'off'
                return {ok:true,alerts}
            }
            const result=await original(data)
            if(result?.model)result.alerts=preferences[result.model]||'off'
            return result
        }
    }""")
    click(page, "restore", "select:0", "tab:shield")
    expect(button).to_have_text("Включить уведомления")
    assert page.evaluate("alertRequests")==[]
    before=page.evaluate("testCalls")
    click(page, "alerts")
    expect(page.locator("#alerts-note")).to_contain_text("системных настроек")
    expect(button).to_have_text("Включить уведомления")
    page.evaluate("window.alertAnswer='on'")
    button.press("Space")
    expect(button).to_have_text("Выключить уведомления")
    expect(button).to_be_focused()
    assert page.evaluate("testCalls")==before
    click(page, "devices", "select:2", "tab:shield")
    expect(button).to_have_text("Включить уведомления")
    click(page, "devices", "select:0", "tab:shield")
    expect(button).to_have_text("Выключить уведомления")
    click(page, "alerts")
    expect(button).to_have_text("Включить уведомления")
    assert page.evaluate("alertRequests")==[dict(op="alerts",value=v) for v in (True,True,False)]
    page.evaluate("window.alertAnswer='fail'")
    click(page, "alerts")
    expect(page.locator("#notice")).to_contain_text("Не удалось изменить настройку")
    expect(button).to_be_enabled()
    page.evaluate("window.alertAnswer='hold'")
    click(page, "alerts")
    expect(button).to_be_disabled()
    click(page, "endSession", "restore", "select:2", "tab:shield")
    page.evaluate("window.alertAnswer='on';window.releaseAlerts()")
    expect(button).to_be_enabled()
    expect(button).to_have_text("Включить уведомления")
    assert len(page.evaluate("alertRequests"))==5


if __name__ == "__main__":
    with sync_playwright() as pw:
        for engine in ("webkit", "chromium"):
            with getattr(pw, engine).launch(headless=True) as browser:
                flows["check"](browser, alerts)
