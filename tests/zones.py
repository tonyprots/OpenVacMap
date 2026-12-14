"""Test multiple zones in a single run using only a synthetic map and a simulated S7."""
import runpy
import sys
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

helpers = runpy.run_path(str(Path(__file__).with_name('interactive.py')))
click, control, drag, flows, inspect = (helpers[k] for k in ('click', 'control', 'drag', 'flows', 'inspect'))


def setup(page):
    page.evaluate(helpers['FLAT'])
    page.evaluate("""() => {
      const channel=window.webkit.messageHandlers.openvacmap, original=channel.postMessage
      window.layoutKey='b'.repeat(32)
      channel.postMessage=async request=>{
        const response=await original(request)
        if(request.op==='map')response.layoutId=layoutKey
        return response
      }
    }""")
    click(page, 'login', 'select:2', 'mapNow', 'scope:zone')
    page.wait_for_selector('#map-plane')
    assert page.evaluate('state.model') == 'roborock.vacuum.a15'


def measure(page, key):
    inspect(page, key)
    gaps = page.evaluate("""() => {
      const gaps=[]
      for(const row of document.querySelectorAll('.zone-tabs,.zone-tools,#zone-groups,.zone-info')){
        const boxes=[...row.children].filter(c=>c.offsetWidth).map(c=>c.getBoundingClientRect())
        for(const [i,a] of boxes.entries())for(const b of boxes.slice(i+1)){
          const gap=Math.max(a.top-b.bottom,b.top-a.bottom,b.left-a.right,a.left-b.right)
          if(gap<7.99)gaps.push(gap)
        }
      }
      return gaps
    }""")
    assert gaps == [], gaps


def zone_group(page):
    setup(page)
    rects = [[12, 30, 55, 55], [94, 78, 142, 98], [165, 18, 194, 54], [155, 88, 195, 129]]
    for i, rect in enumerate(rects):
        if i:
            click(page, 'zones:add')
            expect(control(page, 'start')).to_be_disabled()
            if i == 1:
                drag(page, rects[0][:2], rects[0][2:])
                assert page.evaluate('zone===null && selectedZones().length===1')
                page.keyboard.press('Escape')
                expect(control(page, 'goTo')).to_be_visible()
                click(page, 'zones:add')
        drag(page, rect[:2], rect[2:])
        assert page.evaluate('selectedZones()') == rects[:i+1]
        expect(page.locator('.map-zone')).to_have_count(i+1)
        if i:
            expect(control(page, 'goTo')).to_have_count(0)
            expect(page.locator('.zone-number')).to_have_count(i+1)
    expect(control(page, 'zones:add')).to_have_count(0)
    click(page, 'passes:2', 'zones:1', 'view:3d')
    assert page.evaluate('zone') == rects[1]
    measure(page, 'zones-180')
    page.mouse.click(*helpers['point'](page, 179, 36))
    assert page.evaluate('zone') == rects[2]
    click(page, 'layers', 'decorate', 'edit:cancel', 'zones:1')
    assert page.evaluate('selectedZones()') == rects
    name = '<b>Под столом</b>'
    click(page, 'zones:groups')
    page.locator('#zone-name').fill(name)
    click(page, 'zones:save', 'zones:remove')
    assert page.evaluate('selectedZones()') == [rects[0], *rects[2:]]
    click(page, 'clearZone', 'passes:1', 'zones:groups')
    expect(page.locator('#zone-groups b')).to_have_count(0)
    expect(control(page, 'zones:use0')).to_contain_text(name)
    click(page, 'zones:use0')
    assert page.evaluate('[selectedZones(),passes]') == [rects, 2]
    assert not page.evaluate('testCalls.some(r=>r.op==="start" || JSON.stringify(r).includes("столом"))')
    page.evaluate("lastMapTry=0; testMapId='c'.repeat(32); testScene.bot=[75,69]")
    click(page, 'mapNow')
    assert page.evaluate('[selectedZones(),zoneGroups.length]') == [[], 1]
    click(page, 'zones:groups', 'zones:use0', 'start')
    page.wait_for_function('testCalls.some(r=>r.op==="start")')
    requests = page.evaluate('testCalls.filter(r=>r.op==="start")')
    assert requests == [dict(op='start', scope='zone', floor=2, passes=2, rooms=[], zones=rects, mapId='c'*32)]
    expect(control(page, 'start')).to_be_disabled()
    page.evaluate('window.sessionClosed()')
    assert page.evaluate('[selectedZones(),zoneGroups.length]') == [[], 0]


def zone_privacy(page):
    setup(page)
    def remember():
        drag(page, (20, 32), (51, 56))
        click(page, 'zones:groups')
        page.locator('#zone-name').fill('Кухня')
        click(page, 'zones:save')
        assert page.evaluate('zoneGroups.length') == 1
    remember()
    click(page, 'zones:groups')
    measure(page, 'groups-180')
    click(page, 'cancel')
    click(page, 'zones:groups', 'zones:delete0', 'cancel', 'clearZone')
    assert page.evaluate('zoneGroups.length') == 0
    for change in ("layoutKey='d'.repeat(32)", 'testScene.walls=[[[50,40],[52,40]]]'):
        remember()
        page.evaluate('lastMapTry=0;'+change)
        click(page, 'mapNow')
        assert page.evaluate('[selectedZones(),zoneGroups.length]') == [[], 0]
    remember()
    page.evaluate('snapshot.floor=3')
    click(page, 'status')
    assert page.evaluate('[selectedZones(),zoneGroups.length]') == [[], 0]


if __name__ == '__main__':
    with sync_playwright() as pw:
        for engine in sys.argv[1:] or ('webkit', 'chromium'):
            with getattr(pw, engine).launch(headless=True) as browser:
                for scenario in (zone_group, zone_privacy, helpers['zone_gestures'], helpers['zone_boundaries']):
                    flows['check'](browser, scenario)
    assert all(not any(entry[k] for k in ('overflow', 'gaps', 'clipped', 'contrast', 'modalGaps'))
               for entry in helpers['results'].values())
