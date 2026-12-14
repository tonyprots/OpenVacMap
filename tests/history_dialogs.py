"""Exercise the cleaning history layout and real backdrop gestures offline."""
import runpy
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

journal = runpy.run_path(str(Path(__file__).with_name("journal.py")))
click, control = journal["click"], journal["control"]


def outside_click(page):
    journal["connect"](page)
    panel = page.locator("#modal")
    opener = control(page, "pane:clean")
    opener.press("Space")
    expect(panel).to_be_visible()
    rect = panel.bounding_box()
    left, top = rect["x"], rect["y"]
    inside = (left + 12, top + 50)
    outside = (left - 40, top + 50)
    for start, end in [(inside, inside), (inside, outside), (outside, inside)]:
        page.mouse.move(*start)
        page.mouse.down()
        page.mouse.move(*end, steps=3)
        page.mouse.up()
        expect(panel).to_be_visible(timeout=500)
    page.mouse.click(*outside, button="right")
    expect(panel).to_be_visible(timeout=500)
    # A click over the map must only dismiss the dialog.
    before = page.evaluate("[chosen.slice(), scope, testCalls.length]")
    page.mouse.click(*outside)
    expect(panel).to_be_hidden(timeout=700)
    assert page.evaluate("[chosen.slice(), scope, testCalls.length]") == before
    assert page.evaluate("!modal.children.length")
    expect(opener).to_be_focused()
    click(page, "pane:clean")
    page.mouse.click(15, 15)
    expect(panel).to_be_hidden(timeout=700)
    click(page, "fan")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    click(page, "tab:history", "report")
    expect(page.locator("#report")).to_be_visible()
    page.mouse.click(15, 15)
    expect(panel).to_be_hidden(timeout=700)
    assert page.evaluate("!window.exports.length && tab==='history'")
    click(page, "report", "cancel")
    expect(panel).to_be_hidden()


def dismiss_while_loading(page):
    journal["connect"](page)
    page.evaluate("window.holdArchive=true")
    click(page, "tab:history", "heat")
    page.wait_for_function("()=>!!window.releaseArchive")
    page.mouse.click(15, 15)
    expect(page.locator("#modal")).to_be_hidden()
    page.evaluate("window.releaseArchive()")
    page.wait_for_function("()=>!busy")
    assert page.evaluate("pastView===null && !modal.open && !$('#record-canvas')")


def dismiss_device_picker(page):
    page.evaluate("""() => {
      const original=bridge.postMessage
      bridge.postMessage=async request=>{
        if(request.op!=='restoreHome')return original(request)
        testCalls.push(request)
        return {ok:true,complete:true,devices:robots,homeIndices:[0,2]}
      }
    }""")
    click(page, "restoreHome")
    expect(control(page, "select:0")).to_be_visible()
    page.mouse.click(15, 15)
    page.wait_for_function("()=>!modal.open && !homeIndices.size")
    assert page.evaluate("choosing && !live && !writable")
    click(page, "connect", "select:0")
    page.wait_for_function("()=>live && !busy")
    assert page.evaluate("!writable && testCalls.slice(0,3).map(r=>r.op).join()==='restoreHome,disable,select'")


def history_layout(page):
    journal["connect"](page)
    click(page, "tab:history")
    rows = page.locator(".run-items")
    expect(rows.locator(".run-link")).to_have_count(10)
    # January has five calendar rows. March 2025 needs six.
    for month in (0, 2):
        page.evaluate("""month=>{
          history=latest.map(r=>({...r,start:new Date(2025,month,new Date(r.start*1000).getDate(),
            new Date(r.start*1000).getHours()).getTime()/1000}))
          monthKey=null
          draw()
        }""", month)
        for width, height in ((1320, 860), (1200, 768), (1050, 692), (1050, 686)):
            page.set_viewport_size(dict(width=width, height=height))
            metrics = page.evaluate("""() => {
              const footer=$('.journal footer'), rows=$('.run-items')
              return [main.scrollHeight-main.clientHeight, rows.scrollHeight-rows.clientHeight,
                footer.getBoundingClientRect().bottom-innerHeight, main.scrollWidth-main.clientWidth]
            }""")
            outer, inner, bottom, horizontal = metrics
            assert outer <= 1 and inner > 0 and bottom <= 0 and horizontal <= 1, (width, height, month, metrics)
            rows.evaluate("r=>r.scrollTop=115")
            page.evaluate("draw()")
            assert rows.evaluate("r=>r.scrollTop") == 115
            click(page, "jourDay:10")
            expect(rows.locator(".run-link")).to_have_count(2)
            assert rows.evaluate("r=>r.scrollTop") == 0
            click(page, "jourDay:0")
            assert rows.evaluate("r=>r.scrollTop") == 0
    rows.evaluate("r=>r.scrollTop=180")
    page.evaluate("journalUpdated=0")
    click(page, "older")
    expect(control(page, "older")).to_have_count(0)
    assert rows.evaluate("r=>r.scrollTop") == 180
    click(page, "month:-1")
    assert rows.evaluate("r=>r.scrollTop") == 0
    click(page, "month:1")
    for width, height in ((1050, 640), (390, 720)):
        page.set_viewport_size(dict(width=width, height=height))
        assert page.evaluate("main.scrollHeight>main.clientHeight && $('.run-items').clientHeight >= $('.run-items').scrollHeight-1")


if __name__ == "__main__":
    with sync_playwright() as pw:
        for engine in sys.argv[1:] or ["webkit", "chromium"]:
            with getattr(pw, engine).launch(headless=True) as browser:
                for scenario in (outside_click, dismiss_while_loading, dismiss_device_picker, history_layout):
                    journal["check"](browser, scenario)
