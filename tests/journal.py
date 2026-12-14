"""Test history, reports and archived maps with a simulated S7 offline, without saving a PNG."""
import base64
import runpy
import struct
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

helpers = runpy.run_path(str(Path(__file__).with_name('interactive.py')))
click, control, drag = (helpers[key] for key in ('click', 'control', 'drag'))
check = helpers['flows']['check']

MOCK = """() => {
  const channel=window.webkit.messageHandlers.openvacmap, original=channel.postMessage
  // Two runs on one day, an interrupted run and a year boundary.
  const row=(day,hour=12,month=0)=>({
    start:new Date(2025,month,day,hour).getTime()/1000,
    area:10,seconds:600,complete:day!==9,canMap:month===0&&day>=8
  })
  window.latest=[row(10,18),row(10,12),...Array.from({length:8},(_,i)=>row(9-i))]
  window.olderRuns=[latest.at(-1),row(30,12,-1),row(26,12,-1)]
  window.exports=[]
  window.drawn=[]
  const fill=CanvasRenderingContext2D.prototype.fillText
  CanvasRenderingContext2D.prototype.fillText=function(text,...args){
    if(this.canvas.id==='report')drawn.push(text)
    return fill.call(this,text,...args)
  }
  channel.postMessage=async request=>{
    if(request.op==='start'&&window.acceptStart){
      Object.assign(snapshot,{state:'cleaning',seconds:0})
      return {ok:true}
    }
    if(request.op==='saveReport'){
      window.exports.push(request)
      return window.cancelExport?{ok:false,cancelled:true}:{ok:true}
    }
    if(!['history','recordMap'].includes(request.op))return original(request)
    testCalls.push({...request})
    if(request.op==='history')return request.offset===10?
      {ok:true,runs:olderRuns,partial:true}:{ok:true,runs:latest,nextOffset:10}
    if(window.holdArchive)await new Promise(resolve=>window.releaseArchive=resolve)
    const index=latest.findIndex(r=>r.start===request.start)
    if(index<0||!latest[index].canMap)return {ok:false,error:'Нет карты'}
    // Map two has a different ID. Map three belongs to another floor.
    const y=15+index*18
    const scene={...testScene,paths:[[[15,y],[88,y],[115,y+8]]]}
    return {ok:true,start:request.start,scene,floor:index===2?3:2,
      archiveId:(index===1?'d':'c').repeat(32)}
  }
}"""


def connect(page):
    page.evaluate(MOCK)
    click(page, 'login', 'select:2', 'mapNow')
    page.wait_for_function('()=>live&&!busy&&canZone()')
    assert page.evaluate('state.model') == 'roborock.vacuum.a15'
    assert page.evaluate('testCalls.every(r=>!["history","recordMap"].includes(r.op))')


def pixels(page, selector):
    """Check canvas pixels and verify that switching layers redraws the image."""
    canvas = page.locator(selector)
    expect(canvas).to_be_visible()
    opaque, colors, fingerprint = canvas.evaluate("""canvas=>{
      const data=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
      const palette=new Set()
      let opaque=0,hash=0
      for(let i=0;i<data.length;i+=4){
        if(data[i+3]!==255)continue
        const rgb=(data[i]<<16)|(data[i+1]<<8)|data[i+2]
        opaque++
        palette.add(rgb)
        hash=(Math.imul(hash,31)+rgb)|0
      }
      return [opaque,palette.size,hash]
    }""")
    assert opaque > 1000 and colors > 2, (selector, opaque, colors)
    return fingerprint


def forecast(page):
    connect(page)
    expect(control(page, 'estimate')).to_be_visible()
    click(page, 'estimate')
    # The sample plan has 140 × 100 cells, covering 35 m² at 1 min/m².
    expect(page.locator('p.forecast')).to_contain_text('Примерно 35 мин')
    click(page, 'scope:zone')
    drag(page, (10, 20), (30, 40))
    click(page, 'zones:add')
    drag(page, (85, 30), (105, 50))
    click(page, 'passes:3')
    expect(page.locator('p.forecast')).to_contain_text('Примерно 6 мин')
    page.evaluate("Object.assign(snapshot,{state:'cleaning',seconds:300})")
    click(page, 'status')
    expect(page.locator('.forecast')).to_have_count(0)
    page.evaluate('snapshot.progressPercent=25')
    click(page, 'status')
    expect(page.locator('.forecast')).to_contain_text('Осталось примерно 15 мин')
    page.evaluate('snapshot.progressPercent=100')
    click(page, 'status')
    expect(page.locator('.forecast')).to_have_count(0)
    assert page.evaluate('testCalls.filter(r=>r.op==="history")') == [{'op': 'history'}]


def own_start(page):
    connect(page)
    page.evaluate("window.acceptStart=true;snapshot.local=true")
    click(page, 'status', 'estimate', 'start')
    page.wait_for_function('()=>startedPlan?.total===2100')
    page.evaluate('snapshot.seconds=60')
    click(page, 'status')
    expect(page.locator('.forecast')).to_contain_text('Осталось примерно 34 мин')
    page.evaluate("snapshot.state='charging';journalUpdated-=5000")
    click(page, 'status', 'tab:history')
    assert page.evaluate('!startedPlan&&testCalls.filter(r=>r.op==="history").length===2')


def calendar_report(page):
    connect(page)
    click(page, 'tab:history')
    rows = page.locator('.run-link')
    expect(rows).to_have_count(10)
    expect(control(page, 'month:-1')).to_be_disabled()
    click(page, 'jourDay:10')
    expect(rows).to_have_count(2)
    expect(control(page, 'jourDay:10')).to_have_attribute('aria-pressed', 'true')
    expect(control(page, 'jourDay:10')).to_have_attribute('title', page.evaluate(
        "new Date(2025,0,10,12).toLocaleDateString('ru',{dateStyle:'long'})+' · 20 м²'"))
    click(page, 'chart:seconds')
    assert control(page, 'jourDay:10').get_attribute('title').endswith('20 мин')
    click(page, 'jourDay:0', 'chart:area')
    expect(rows).to_have_count(10)
    page.evaluate('journalUpdated=0')
    click(page, 'older')
    expect(control(page, 'older')).to_have_count(0)
    expect(rows).to_have_count(10)
    expect(page.locator('.journal footer')).to_contain_text('Загружено · 12')
    expect(page.locator('.journal footer')).to_contain_text('Робот передал не все записи.')
    assert page.evaluate('testCalls.filter(r=>r.op==="history")') == [
        {'op': 'history'}, {'op': 'history', 'offset': 10}]
    click(page, 'jourDay:10', 'report')
    # The day filter must leave the full month in the report.
    expect(page.locator('#report')).to_have_attribute('role', 'img')
    assert 'Уборок 10' in page.locator('#report').get_attribute('aria-label')
    january = pixels(page, '#report')
    page.evaluate('window.cancelExport=true')
    click(page, 'saveReport')
    expect(page.locator('#export-message')).to_be_hidden()
    page.evaluate('window.cancelExport=false')
    click(page, 'saveReport')
    expect(page.locator('#export-message')).to_have_text('Отчёт сохранён.')
    data = page.evaluate('window.exports.at(-1)')
    assert set(data) == {'op', 'month', 'png'} and data['month'] == 202501
    raw = base64.b64decode(data['png'], validate=True)
    assert raw[:8] == b'\x89PNG\r\n\x1a\n' and struct.unpack('>II', raw[16:24]) == (1440, 1080)
    assert not any(token in ' '.join(page.evaluate('window.drawn')) for token in ('S7', 'Кабинет', 'Зал'))
    click(page, 'cancel', 'month:-1')
    expect(rows).to_have_count(2)
    expect(control(page, 'month:-1')).to_be_disabled()
    assert page.evaluate('selectedDay===0')
    click(page, 'report')
    assert pixels(page, '#report') != january
    click(page, 'saveReport')
    assert page.evaluate('window.exports.at(-1).month') == 202412
    click(page, 'cancel', 'month:1')
    expect(rows).to_have_count(10)
    assert page.evaluate('!testCalls.some(r=>r.op==="recordMap")')


def archive(page):
    connect(page)
    click(page, 'scope:zone')
    drag(page, (10, 20), (30, 40))
    click(page, 'passes:2')
    page.evaluate("""()=>{
      window.liveFrame=frame
      window.liveState=()=>JSON.stringify([frame,scope,selectedZones(),passes,revision])
      window.beforeHistory=liveState()
    }""")
    click(page, 'tab:history')
    starts = page.evaluate('latest.filter(r=>r.canMap).map(r=>r.start)')
    click(page, 'past:'+str(starts[0]))
    route = pixels(page, '#record-canvas')
    assert page.evaluate('pastView.maps.length===1 && !pastView.heat')
    click(page, 'pastLayer:heat')
    page.wait_for_function('()=>pastView?.heat&&!pastView.loading', timeout=15000)
    assert page.evaluate('pastView.maps.map(r=>r.start)') == [starts[0], starts[3]]
    assert page.evaluate('pastView.skipped') == 2
    assert page.evaluate('testCalls.filter(r=>r.op==="recordMap")') == [
        {'op': 'recordMap', 'start': start} for start in starts]
    assert pixels(page, '#record-canvas') != route
    click(page, 'pastLayer:route')
    assert pixels(page, '#record-canvas') == route
    click(page, 'cancel', 'tab:map')
    assert page.evaluate('frame===liveFrame && beforeHistory===liveState()')
    expect(page.locator('.map-zone')).to_have_count(1)
    assert not page.evaluate('writable||testCalls.some(r=>["start","enable","goTo"].includes(r.op))')


def cancelled_archive(page):
    connect(page)
    page.evaluate('window.holdArchive=true')
    click(page, 'tab:history', 'heat')
    page.wait_for_function('()=>!!window.releaseArchive')
    click(page, 'cancel')
    page.evaluate('window.releaseArchive()')
    page.wait_for_function('()=>!busy')
    expect(page.locator('dialog[open],#record-canvas')).to_have_count(0)
    assert page.evaluate('pastView===null && testCalls.filter(r=>r.op==="recordMap").length===1')
    click(page, 'disconnect')
    assert page.evaluate('history===null && monthKey===null && moreOffset===null && !frame')


if __name__ == '__main__':
    with sync_playwright() as pw:
        for engine in sys.argv[1:] or ('webkit', 'chromium'):
            with getattr(pw, engine).launch(headless=True) as browser:
                for scenario in (forecast, own_start, calendar_report, cancelled_archive, archive):
                    check(browser, scenario)
