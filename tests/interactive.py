"""Test controls, gestures and zone selection in WebKit and Chromium without a robot."""
import json
import runpy
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
DRAFTS = HERE.parent / 'drafts'
flows = runpy.run_path(str(HERE/'flows.py'))
click, pressed, control = (flows[k] for k in ('click','pressed','control'))
sweep = Path(__file__).with_name('layout.js').read_text()
results = {}
# Synthetic room grid with doorways and a narrow hallway.
FLAT = """
() => {
  const width=220,height=158
  const cells=new Uint8Array(width*height)
  function rect(l,t,r,b,color=1){
    for(let y=t;y<b;y++)cells.fill(color,(height-1-y)*width+l,(height-1-y)*width+r)
  }
  function room(id,l,t,r,b) {
    rect(l-2,t-2,r+2,b+2)
    rect(l,t,r,b,id*8+7)
  }
  room(16,6,16,85,146)
  room(17,87,16,145,73)
  room(18,147,8,212,73)
  room(19,147,75,212,145)
  room(20,87,75,145,100)
  room(21,87,102,121,145)
  room(22,123,102,145,145)
  rect(85,77,87,94,167)
  rect(108,73,125,75,167)
  rect(145,76,147,94,167)
  rect(153,73,171,75,159)
  rect(97,100,112,102,167)
  rect(126,100,141,102,167)
  rect(127,145,141,147,7)
  rect(7,28,12,45,1)
  rect(28,16,37,21,1)
  rect(203,112,212,135,1)
  rect(110,16,120,31,1)
  rect(41,98,43,100,1)
  rect(42,122,44,124,1)
  rect(67,98,69,100,1)
  rect(67,122,69,124,1)
  rect(150,12,164,14,1)
  rect(85,144,122,146,1)
  const paths=[[[61,23],[62,29],[75,30],[76,83],[40,83],[40,90],[80,90],[83,86],
    [95,86],[141,86],[156,88],[157,98],[156,135],[162,138],[197,138],[197,84],[191,84],
    [191,134],[185,134],[185,84],[179,84],[179,134],[173,134],[173,84],[167,84],[167,134],
    [160,134],[160,85],[142,84],[69,84],[58,34],[61,23]]]
  testScene={width,height,cells:btoa(String.fromCharCode(...cells)),bot:[61,23],dock:[61,20],
    walls:[],forbidden:[],dry:[],paths}
  snapshot.rooms=['Гостиная','Кухня','Спальня','Кабинет','Коридор','Ванная','Прихожая'].map((name,i)=>({name,id:16+i}))
  Object.assign(snapshot,{battery:100,area:39.2,seconds:2820,water:202,firmware:'1.0'})
}
"""


def inspect(page, name):
    engine=page.context.browser.browser_type.name
    page.wait_for_timeout(200)
    entry=page.evaluate(sweep)
    entry['clipped']=page.evaluate("""() => [...document.querySelectorAll('button,h1,h2,h3,p,.metric,.maphead,.account,.actions,.device,.connection,dialog[open],#panel,.zone-info')].filter(e=>e.offsetWidth&&e.scrollWidth>e.clientWidth+1).map(e=>e.className+':'+e.textContent.slice(0,20))""")
    entry['modalGaps']=page.evaluate("""() => [...document.querySelectorAll('dialog[open] .mode')].slice(1).map(e=>e.getBoundingClientRect().top-e.previousElementSibling.getBoundingClientRect().bottom).filter(g=>g<8)""")
    results[engine+'-'+name]=entry
    if engine=='webkit':
        page.screenshot(path=DRAFTS/f'flat-{name}.png')
    for key in ('overflow','gaps','clipped','contrast','modalGaps'):
        if entry[key]:
            print(engine,name,key,entry[key],flush=True)
    assert entry['favicon']=='ok'


def point(page,x,y):
    """Target the visible cell center even if the app's coordinate conversion is wrong."""
    return page.evaluate("""([x,y])=>{
        const mark=document.createElementNS('http://www.w3.org/2000/svg','circle')
        mark.setAttribute('cx',x)
        mark.setAttribute('cy',y)
        mark.setAttribute('r',1)
        document.querySelector('#map-plane').append(mark)
        const rect=mark.getBoundingClientRect()
        mark.remove()
        return [rect.left+rect.width/2,rect.top+rect.height/2]
    }""",[x,y])


def drag(page,start,end):
    a=point(page,*start)
    b=point(page,*end)
    page.mouse.move(*a)
    page.mouse.down()
    page.mouse.move(*b,steps=6)
    page.mouse.up()
    page.wait_for_timeout(100)


def check_corners(page,start,end):
    """Both physical ends of the diagonal must coincide with the visible rectangle corners."""
    for x,y in (start,end):
        assert page.evaluate("""([x,y])=>[...document.querySelectorAll('.map-zone circle')].some(node=>{
            const r=node.getBoundingClientRect()
            return Math.hypot(r.left+r.width/2-x,r.top+r.height/2-y)<1
        })""",[x,y]),(x,y,page.evaluate('zone'))


def preview(page):
    page.evaluate(FLAT)
    click(page,'restore','select:0','mapNow')
    page.wait_for_function('()=>viewport.width>0')
    assert page.evaluate('[...document.querySelectorAll("#stats .metric span")].map(e=>e.textContent)')==['Заряд','Убрано','Время']
    assert page.locator('#panel [data-act="start"]').text_content()=='Начать уборку'
    page.wait_for_function('() => !!document.querySelector("#map-plane")')
    corridor=page.locator('#art [data-room="20"] text')
    expect(corridor).to_have_count(1)
    corridor.click()
    pressed(page,'room:20')
    corridor.click()
    expect(control(page,'start')).to_be_disabled()
    click(page,'scope:all')
    page.mouse.move(4,4)
    inspect(page,'2d')
    click(page,'view:3d')
    inspect(page,'3d')
    page.mouse.click(*point(page,131,123))
    pressed(page,'room:22')
    click(page,'room:16','passes:2')
    inspect(page,'rooms')
    click(page,'scope:zone')
    drag(page,(94,78),(142,98))
    assert page.evaluate('zone')==[94,78,142,98],page.evaluate('zone')
    inspect(page,'zone')
    for name in ('fan','water'):
        click(page,name)
        assert page.evaluate('document.activeElement.id')=='modal-title'
        page.wait_for_function('()=>viewport.width===0')
        options=page.locator('#modal .mode')
        expect(page.locator('#modal .mode[aria-pressed=true] > svg')).to_have_count(1)
        options.first.hover()
        inspect(page,name)
        page.keyboard.press('Escape')
        page.wait_for_function('()=>viewport.width>0')
    for w,h in [(1050,692),(1440,900),(430,900),(360,780)]:
        page.set_viewport_size(dict(width=w,height=h))
        inspect(page,f'zone-{w}')
        click(page,'scope:rooms','room:20')
        inspect(page,f'rooms-{w}')
        click(page,'scope:zone')
    page.set_viewport_size(dict(width=1320,height=830))
    page.wait_for_timeout(200)
    assert [r['op'] for r in page.evaluate('testCalls')]==['restore','select','map']


def zone_gestures(page):
    click(page,'restore','select:0','mapNow')
    # Measure the rendered grid once the map replaces the placeholder.
    page.wait_for_function('()=>!mapFlight&&viewport?.width>0&&!!document.querySelector("#map-plane")')
    page.evaluate('() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
    x,y=point(page,70,50)
    assert page.evaluate('([x,y])=>!!document.elementFromPoint(x,y)?.closest("[data-unassigned]")',[x,y]),(x,y)
    page.mouse.click(x,y)
    expect(page.locator('#modal')).to_contain_text('без отдельной комнаты')
    page.get_by_role('button',name='Выделить зону',exact=True).click()
    expect(control(page,'start')).to_be_disabled()
    drag(page,(45,41),(49,47))
    expect(control(page,'start')).to_be_disabled()
    for view in ['2d','3d']:
        click(page,'center','view:'+view)
        page.evaluate("""() => {
          mapGesture({type:'zoom',delta:Math.log(1.3)})
          mapGesture({type:'pan',dx:24,dy:-26})
          mapGesture({type:'rotate',delta:28})
        }""")
        page.wait_for_timeout(150)
        assert page.evaluate('angle===28&&Math.abs(zoom-1.3)<.001&&dx===24&&dy===-26')
        p,q=point(page,86,65),point(page,54,35)
        drag(page,(86,65),(54,35))
        check_corners(page,p,q)
        assert page.evaluate('zone')==[54,35,86,65], page.evaluate('zone')
        expect(page.locator('.map-zone')).to_have_count(1)
        drag(page,(86,65),(94,60))
        assert page.evaluate('zone')==[54,35,94,60], page.evaluate('zone')
        drag(page,(70,50),(76,56))
        assert page.evaluate('zone')==[60,41,100,66],page.evaluate('zone')
        if view=='2d':
            click(page,'clearZone')
    click(page,'passes:3','start')
    page.wait_for_function("() => testCalls.some(r=>r.op==='start')")
    calls=page.evaluate('testCalls')
    assert calls[-2:]==[{'op':'enable'},{'op':'start','scope':'zone','floor':2,'passes':3,'rooms':[],'zone':[60,41,100,66],'mapId':'a'*32}],calls
    expect(control(page,'start')).to_be_disabled()
    pressed(page,'scope:zone')
    assert page.evaluate("testCalls.filter(r=>r.op==='start').length")==1


def zone_boundaries(page):
    """Ignore drag starts in the margins. Never snap them to the edge or show a zero-area zone."""
    click(page,'login','select:0','mapNow','scope:zone')
    drag(page,(-5,35),(40,62))
    assert page.evaluate('zone') is None
    expect(control(page,'start')).to_be_disabled()
    page.mouse.move(*point(page,40,40))
    page.mouse.down()
    page.mouse.move(*point(page,82,40),steps=3)
    page.wait_for_timeout(100)
    expect(page.locator('.map-zone')).to_have_count(0)
    page.mouse.move(*point(page,82,62))
    page.mouse.up()
    assert page.evaluate('zone')==[40,40,82,62]
    click(page,'clearZone','plus')
    page.wait_for_timeout(100)
    drag(page,(50,39),(85,58))
    assert page.evaluate('zone')==[50,39,85,58]
    check_corners(page,point(page,50,39),point(page,85,58))
    click(page,'clearZone')
    # The last trackpad movement arrives in the same frame as the mouse press.
    a,b=point(page,50,39),point(page,85,58)
    page.evaluate("""() => {
        const x=document.querySelector('#map-plane').getBoundingClientRect().width
        document.addEventListener('pointerdown',()=>mapGesture({type:'pan',dx:x*10/140,dy:0}),{once:true,capture:true})
    }""")
    drag(page,(50,39),(85,58))
    assert page.evaluate('zone')==[40,39,75,58]
    check_corners(page,a,b)
    assert page.evaluate("testCalls.map(r=>r.op)")==['login','select','map']


def continuity(page):
    click(page,'login','select:0','mapNow','scope:rooms','room:18')
    page.evaluate('snapshot.rooms.reverse()')
    click(page,'status')
    pressed(page,'room:18')
    page.evaluate('snapshot.rooms[0].name="Новое имя"')
    click(page,'status')
    pressed(page,'room:18',False)
    expect(control(page,'start')).to_be_disabled()
    click(page,'room:18')
    page.evaluate('snapshot.roomsStale=true')
    click(page,'status')
    expect(control(page,'start')).to_be_disabled()
    expect(page.locator('#map-plane')).to_have_count(1)
    page.evaluate("snapshot.ok=false;snapshot.error='RR-STATUS-WAIT'")
    click(page,'status')
    expect(page.locator('.status')).to_contain_text('Данные на')
    expect(page.locator('#stats')).to_contain_text('93')
    expect(control(page,'start')).to_be_disabled()
    page.evaluate('snapshot.ok=true;snapshot.roomsStale=false')
    click(page,'status')
    pressed(page,'room:18')
    expect(control(page,'start')).to_be_enabled()
    page.evaluate("snapshot.state='offline';snapshot.floor=null")
    click(page,'status')
    pressed(page,'room:18')
    expect(page.locator('#map-plane')).to_have_count(1)
    expect(control(page,'start')).to_be_disabled()
    page.evaluate("snapshot.state='charging';snapshot.floor=2")
    click(page,'status')
    page.evaluate("snapshot.floor=null")
    click(page,'status')
    expect(page.locator('#map-plane')).to_have_count(1)
    expect(control(page,'start')).to_be_disabled()
    assert page.evaluate('!canZone()&&frame.mapId===null&&!canDecorate()')
    page.evaluate("snapshot.floor=2")
    click(page,'status')
    assert page.evaluate('frame.floor===state.floor&&refreshAt>0&&!canZone()')
    page.evaluate("lastMapTry=0")
    click(page,'mapNow')
    click(page,'scope:zone')
    drag(page,(20,20),(50,50))
    click(page,'mapNow')
    assert page.evaluate('!!zone&&testCalls.filter(r=>r.op==="map").length===2')
    page.evaluate('lastMapTry=0')
    click(page,'mapNow')
    pressed(page,'scope:zone')
    expect(control(page,'start')).to_be_disabled()
    page.evaluate('snapshot.floor=3')
    click(page,'status')
    expect(page.locator('#map-plane')).to_have_count(0)
    expect(control(page,'start')).to_be_disabled()
    page.evaluate('testScene=null;lastMapTry=0')
    click(page,'mapNow')
    expect(page.locator('#art img')).to_have_count(1)
    expect(control(page,'start')).to_be_disabled()


def access(page):
    page.evaluate('snapshot.local=false;snapshot.localPending=true')
    click(page,'login','select:0')
    expect(page.locator('main')).to_contain_text('Ищу робота по Wi-Fi')
    page.evaluate("""()=>{
      snapshot.local=true;snapshot.localPending=false
      const bridge=window.webkit.messageHandlers.openvacmap, original=bridge.postMessage
      bridge.postMessage=async request=>{
        const result=await original(request)
        if(request.op!=='enable')return result
        if(window.holdAccess)await new Promise(resolve=>window.releaseAccess=resolve)
        return {ok:false,error:'Отмена'}
      }
    }""")
    click(page,'fan','fan:102')
    assert page.evaluate('testCalls.length')==2
    click(page,'fan','fan:103')
    expect(page.locator('#notice')).to_contain_text('Отмена')
    expect(page.locator('#head')).to_contain_text('Просмотр')
    page.evaluate('window.holdAccess=true')
    click(page,'start')
    page.wait_for_function("()=>typeof releaseAccess==='function'")
    page.evaluate('window.sessionClosed();releaseAccess()')
    flows['expect_start'](page)
    assert page.evaluate('testCalls.map(r=>r.op)')==['login','select','status','enable','enable']


def deferred_actions(page):
    """Native cancellation keeps the zone. A late status update must not restore a cleared selection."""
    click(page,'login','select:0','mapNow','scope:zone')
    drag(page,(65,20),(90,45))
    page.evaluate("""()=>{
      const bridge=window.webkit.messageHandlers.openvacmap, original=bridge.postMessage
      bridge.postMessage=async request=>{
        const result=await original(request)
        if(request.op==='start')return {ok:false,cancelled:true,error:'Отмена'}
        if(request.op==='status'&&window.holdStatus)await new Promise(r=>window.releaseStatus=r)
        if(request.op==='setWater'){snapshot.water=request.value;return {ok:true}}
        if(request.op==='map'&&window.mapFailure)return {ok:false,error:'Тайм-аут'}
        return result
      }
    }""")
    click(page,'start')
    expect(control(page,'start')).to_be_enabled()
    assert page.evaluate('zone')==[65,20,90,45]
    page.evaluate('window.mapFailure=true;lastMapTry=0')
    click(page,'mapNow')
    expect(page.locator('#map-plane')).to_have_count(1)
    expect(control(page,'start')).to_be_disabled()
    page.evaluate('window.holdStatus=true')
    click(page,'scope:rooms','room:18','status','start','room:18')
    page.evaluate('releaseStatus();window.holdStatus=false')
    pressed(page,'room:18',False)
    expect(control(page,'start')).to_be_disabled()
    click(page,'water','water:200')
    expect(control(page,'water')).to_contain_text('Выключена')
    assert page.evaluate("testCalls.filter(r=>r.op==='start').length")==1
    assert page.evaluate("testCalls.filter(r=>r.op==='setWater')")==[{'op':'setWater','value':200}]


def pause_pending_map(page):
    """A failed snapshot allows pausing. Explicitly locking the app cancels a queued command."""
    page.evaluate("""()=>{
      snapshot.state='cleaning'
      const bridge=window.webkit.messageHandlers.openvacmap, original=bridge.postMessage
      bridge.postMessage=async request=>{
        const result=await original(request)
        if(request.op==='map'&&window.holdMap)return {ok:false,error:'Тайм-аут'}
        if(request.op==='pause')return {ok:true}
        return result
      }
    }""")
    click(page,'login','select:0','mapNow')
    for revoke in (False,True):
        page.evaluate("window.holdMap=true;window.finishMap=null;lastMapTry=0;void getMap(true)")
        page.wait_for_function('()=>!!window.finishMap')
        click(page,'pause','pause')
        if revoke:click(page,'relock')
        page.evaluate("finishMap()")
        page.wait_for_function("()=>!busy&&!waiting&&!mapFlight")
        assert page.evaluate("testCalls.filter(r=>r.op==='pause').length")==1
        assert page.evaluate('frame.mapId===null')
        if not revoke:click(page,'status')
    assert not page.evaluate('writable||remote')


def movement(page):
    """Ignore gestures outside the map. Zooming preserves the point under the cursor."""
    click(page,'login','select:0','mapNow')
    page.wait_for_function('()=>viewport.width>0')
    before=point(page,85,68)
    page.evaluate("p=>mapGesture({type:'zoom',x:p[0],y:p[1],delta:Math.log(1.6)})",before)
    page.wait_for_timeout(120)
    assert max(abs(a-b) for a,b in zip(before,point(page,85,68)))<2
    page.evaluate("p=>mapGesture({type:'rotate',x:p[0],y:p[1],delta:30})",before)
    page.wait_for_timeout(120)
    assert max(abs(a-b) for a,b in zip(before,point(page,85,68)))<2
    drag(page,(85,68),(88,72))
    assert page.evaluate('scope')=='all'
    click(page,'center','rotate')
    page.wait_for_timeout(80)
    assert page.evaluate('angle')==90
    click(page,'center')
    assert page.evaluate('angle===0&&zoom===1&&dx===0&&dy===0')
    click(page,'layers')
    page.wait_for_function('()=>viewport.width===0')
    page.evaluate("mapGesture({type:'zoom',delta:1})")
    assert page.evaluate('zoom')==1
    click(page,'cancel','tab:shield')
    page.wait_for_function('()=>viewport.width===0')
    assert page.evaluate("testCalls.map(r=>r.op)")==['login','select','map']


def home_access(page):
    """Require one owner confirmation at home. Cancellation, viewing and switching clear control."""
    page.evaluate("""() => {
      const channel=window.webkit.messageHandlers.openvacmap, original=channel.postMessage
      let permit=false
      channel.postMessage=async request=>{
        if(request.op==='restoreHome'){
          testCalls.push(request)
          permit=true
          return {ok:true,complete:true,devices:window.many?robots:[{...robots[0],name:'Roborock S8'}],
            homeIndices:window.many?[0,2]:[0]}
        }
        if(request.op==='disable'||request.op==='devices')permit=false
        let response=await original(request)
        if(request.op==='select'&&permit){
          if(window.waitSelect)await new Promise(r=>window.finishSelect=r)
          if(permit&&!window.expired)response.homeControl=true
          permit=false
        }
        return response
      }
    }""")
    click(page,'restoreHome')
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(control(page,'select:0')).to_have_count(0)
    inspect(page,'home-select')
    expect(control(page,'relock')).to_be_visible()
    assert page.evaluate('writable&&!remote')
    click(page,'fan','fan:103')
    assert page.evaluate('testCalls.map(r=>r.op)')==['restoreHome','select','map','setFan']
    page.evaluate('window.many=true')
    click(page,'relock','disconnect','restoreHome','cancel','connect','select:0')
    assert not page.evaluate('writable')
    assert page.evaluate("testCalls.slice(-3).map(r=>r.op)")==['restoreHome','disable','select']
    page.evaluate('window.waitSelect=true')
    click(page,'disconnect','restoreHome','select:0')
    page.wait_for_function('()=>!!window.finishSelect')
    page.keyboard.press('Escape')
    page.evaluate('window.finishSelect()')
    expect(page.locator('#head')).to_contain_text('Просмотр')
    assert not page.evaluate('writable')
    page.evaluate('window.many=false;window.waitSelect=false;window.expired=true')
    click(page,'disconnect','restoreHome')
    expect(page.locator('#head')).to_contain_text('Просмотр')
    page.evaluate('window.expired=false;window.many=true')
    click(page,'disconnect','restoreHome','select:0')
    assert page.evaluate('writable&&!remote')
    page.evaluate('window.many=false;snapshot.local=false;snapshot.localPending=true')
    click(page,'disconnect','restoreHome','start')
    assert page.evaluate('writable&&!remote')
    assert not page.evaluate("testCalls.some(r=>['enable','enableRemote','start'].includes(r.op))")
    click(page,'tab:shield','devices','select:0')
    assert not page.evaluate('writable')


PRESET_MOCK = """
() => {
  const channel=webkit.messageHandlers.openvacmap, original=channel.postMessage
  snapshot.roomRefs=Object.fromEntries(snapshot.rooms.map(r=>[r.id,String(r.id).padStart(32,'0')]))
  snapshot.presets=[]
  channel.postMessage=async request=>{
    if(['saveProfile','deleteProfile','setProfile'].includes(request.op)){
      testCalls.push(request)
      if(request.op==='deleteProfile'){
        snapshot.presets=snapshot.presets.filter(p=>p.name!==request.name)
      }else if(request.op==='saveProfile'){
        if(request.previous)snapshot.presets=snapshot.presets.map(p=>p.name===request.previous?request.record:p)
        else snapshot.presets.push(request.record)
      }else if(window.refuse)return {ok:false,cancelled:true,error:'Отмена'}
      else if(window.partial){snapshot.fan=request.fan;return {ok:false,error:'Проверьте режим'}}
      else Object.assign(snapshot,{fan:request.fan,water:request.water})
      return {ok:true,presets:structuredClone(snapshot.presets)}
    }
    return original(request)
  }
}
"""

def presets(page):
    """Saving never controls the device. Choosing a mode keeps the target and does not start cleaning."""
    page.evaluate(FLAT)
    page.evaluate(PRESET_MOCK)
    click(page,'restore','select:0','mapNow')
    page.evaluate("openvacmapMenu('k')")
    expect(control(page,'applyProfile:0')).to_be_enabled()
    pressed(page,'applyProfile:0')
    page.keyboard.press('ArrowDown')
    page.keyboard.press('ArrowDown')
    expect(control(page,'applyProfile:1')).to_be_focused()
    inspect(page,'profiles')
    click(page,'editProfile')
    page.fill('#custom-name','Мой режим')
    page.select_option('#custom-fan','104')
    page.select_option('#custom-water','201')
    inspect(page,'editor')
    click(page,'saveProfile')
    expect(control(page,'applyProfile:4')).to_be_enabled()
    assert page.evaluate('testCalls.map(r=>r.op)')==['restore','select','map','saveProfile']
    assert not page.evaluate('writable')
    for w,h in [(1050,692),(430,900),(360,780)]:
        page.set_viewport_size(dict(width=w,height=h))
        inspect(page,f'profiles-{w}')
        click(page,'editProfile')
        inspect(page,f'editor-{w}')
        page.get_by_role('button',name='Назад',exact=True).click()
    page.keyboard.press('Escape')
    page.set_viewport_size(dict(width=1320,height=830))
    click(page,'disconnect','restore','select:0','mapNow','scope:zone')
    drag(page,(94,78),(142,98))
    click(page,'passes:2','profiles','applyProfile:4')
    assert page.evaluate("testCalls.slice(-2)")==[{'op':'enable'},{'op':'setProfile','fan':104,'water':201}]
    click(page,'status')
    expect(control(page,'profiles')).to_contain_text('Мой режим')
    assert page.evaluate('[zone,passes]')==[[94,78,142,98],2]
    page.evaluate("window.refuse=true")
    click(page,'profiles','applyProfile:2')
    expect(control(page,'start')).to_be_enabled()
    assert page.evaluate("state.fan===104&&state.water===201")
    page.evaluate('window.refuse=false;window.partial=true')
    click(page,'profiles','applyProfile:2')
    expect(control(page,'start')).to_be_disabled()
    page.evaluate("snapshot.ok=false;snapshot.error='Ошибка проверки'")
    click(page,'checkProfile')
    expect(page.locator('.connection')).to_contain_text('Восстанавливаю связь')
    expect(control(page,'start')).to_be_disabled()
    assert page.evaluate("stale&&!checkProfile&&nextRead>now()")
    page.evaluate('snapshot.ok=true;nextRead=0')
    expect(control(page,'profiles')).to_contain_text('Вручную')
    assert page.evaluate("state.fan===102&&state.water===201")
    assert not page.evaluate("testCalls.some(r=>['start','setFan','setWater','enableRemote'].includes(r.op))")
    page.evaluate("window.sessionClosed()")
    assert page.evaluate("!personal.length&&!pickedPreset")


def activity(page):
    """Read progress and warnings from the robot. Menu navigation sends no control commands."""
    page.evaluate(FLAT)
    page.evaluate("Object.assign(snapshot,{state:'cleaning',progressPercent:43,waterShortage:true})")
    click(page,'restore','select:0','mapNow')
    expect(page.locator('progress')).to_have_attribute('value','43')
    expect(page.locator('.warning')).to_be_visible()
    inspect(page,'activity')
    click(page,'profiles')
    expect(control(page,'applyProfile:1')).to_be_enabled()
    click(page,'applyProfile:1')
    expect(page.locator('#modal')).to_contain_text('после завершения уборки')
    click(page,'cancel')
    page.evaluate('delete snapshot.progressPercent;delete snapshot.waterShortage;openvacmapMenu("r")')
    expect(page.locator('progress,.warning')).to_have_count(0)
    page.evaluate("openvacmapMenu('+')")
    expect(control(page,'minus')).to_be_enabled()
    page.evaluate("openvacmapMenu('0')")
    expect(control(page,'minus')).to_be_disabled()
    page.evaluate("openvacmapMenu('4')")
    expect(control(page,'tab:shield')).to_have_attribute('aria-current','page')
    page.evaluate("openvacmapMenu('k')")
    expect(control(page,'editProfile')).to_be_visible()
    assert page.evaluate('testCalls.map(r=>r.op)')==['restore','select','map','status']


def room_presets(page):
    """Test two presets, room selection without side effects, binding checks and deletion."""
    page.evaluate(FLAT)
    page.evaluate(PRESET_MOCK)
    page.evaluate("snapshot.profileAllowed=false;snapshot.profileBlock='rooms';snapshot.customRoute=true")
    click(page,'restore','select:0','newPreset')
    page.fill('#custom-name','После ужина')
    page.select_option('#custom-fan','108')
    page.check('input[value="17"]')
    page.check('input[value="20"]')
    page.select_option('#custom-passes','2')
    inspect(page,'room-preset')
    click(page,'saveProfile','applyProfile:4')
    expect(page.locator('#modal')).to_contain_text('настройки по комнатам')
    page.get_by_role('button',name='Назад',exact=True).click()
    click(page,'editProfile')
    page.fill('#custom-name','После ужина')
    click(page,'saveProfile')
    expect(page.locator('#preset-error')).to_contain_text('уже есть')
    page.fill('#custom-name','<b>Утро</b>')
    click(page,'saveProfile')
    expect(page.locator('#modal b')).to_have_count(0)
    expect(control(page,'applyProfile:5')).to_contain_text('<b>Утро</b>')
    assert page.evaluate("testCalls.map(r=>r.op)")==['restore','select','saveProfile','saveProfile']
    assert sorted(page.evaluate('Object.keys(testCalls[2].record)'))==['fan','name','passes','refs','water']
    assert page.evaluate('testCalls[2].record.refs.length===2&&testCalls[2].record.refs.every(validRef)')
    click(page,'cancel','disconnect')
    page.evaluate("snapshot.profileAllowed=true;delete snapshot.profileBlock;snapshot.customRoute=false")
    click(page,'restore','select:0','profiles','editProfile:5')
    page.fill('#custom-name','Утром')
    click(page,'saveProfile:5')
    inspect(page,'my-presets')
    click(page,'editProfile:5','removePreset:5','deleteProfile:5')
    expect(control(page,'applyProfile:5')).to_have_count(0)
    click(page,'applyProfile:4')
    pressed(page,'room:17')
    pressed(page,'room:20')
    pressed(page,'passes:2')
    click(page,'status')
    expect(control(page,'profiles')).to_contain_text('После ужина')
    page.evaluate("snapshot.roomRefs[20]='a'.repeat(32)")
    click(page,'scope:all','status','profiles','applyProfile:4')
    expect(page.locator('#modal')).to_contain_text('Выберите комнаты заново')
    assert page.evaluate("testCalls.filter(r=>r.op==='setProfile').length===1&&!testCalls.some(r=>r.op==='start')")


def finished_route(page):
    """Hide the route without affecting mapId, rooms or the next cleaning run."""
    page.evaluate(FLAT)
    page.evaluate("""()=>{
      const channel=webkit.messageHandlers.openvacmap, original=channel.postMessage
      channel.postMessage=async request=>{
        if(request.op==='hideFinished'){snapshot.hideFinished=request.value;testCalls.push(request);return {ok:true}}
        return original(request)
      }
    }""")
    click(page,'restore','select:0','mapNow','scope:rooms','room:17')
    assert page.evaluate('canClearRoute()')
    click(page,'clearRoute')
    assert page.evaluate('!frame.scene.paths.length&&frame.mapId===testMapId&&showPath')
    pressed(page,'room:17')
    page.evaluate('lastMapTry=0')
    click(page,'mapNow')
    assert page.evaluate('!frame.scene.paths.length')
    page.evaluate("snapshot.state='cleaning';testScene.paths=[[[21,30],[24,32]]]")
    click(page,'status')
    page.evaluate('lastMapTry=0')
    click(page,'mapNow')
    assert page.evaluate('frame.scene.paths.length===1&&routeVisible()')
    expect(control(page,'clearRoute')).to_have_count(0)
    page.evaluate("snapshot.state='charging'")
    click(page,'status','layers')
    inspect(page,'route-layers')
    click(page,'hideFinished','cancel')
    assert page.evaluate('!routeVisible()')
    click(page,'disconnect','restore','select:0','mapNow')
    assert page.evaluate('hideFinished&&!routeVisible()')
    page.evaluate("snapshot.state='cleaning'")
    click(page,'status')
    assert page.evaluate('routeVisible()&&!frame.scene.paths.length')
    page.evaluate("lastMapTry=0;testScene.paths=[[[21,30],[24,33]]]")
    click(page,'mapNow')
    assert page.evaluate("frame.scene.paths.length===1")
    assert page.evaluate("testCalls.every(r=>['map','status','restore','select','disconnect','hideFinished'].includes(r.op))")


def route_visit(page):
    """Leaving the map ends the view. Each new route has its own marker."""
    page.evaluate(FLAT)
    page.evaluate("""()=>{
      const channel=webkit.messageHandlers.openvacmap, original=channel.postMessage
      let seen=0, pending=0, sequence=0
      window.testRun=1
      channel.postMessage=async request=>{
        if(request.op==='routeViewed'){
          testCalls.push(request)
          if(!pending||request.mapId!==testMapId||Object.keys(request).length!==2)return {ok:false}
          seen=pending
          pending=0
          return {ok:true}
        }
        if(request.op!=='map')return original(request)
        testMapId=(++sequence).toString(16).padStart(32,'0')
        pending=testRun
        return {...await original(request),routeSeen:seen===testRun}
      }
    }""")
    receipts="testCalls.filter(r=>r.op==='routeViewed').length"
    first=page.locator('#art path[d^="M61 23L62 29L75 30"]')
    click(page,'restore','select:0','mapNow','view:3d','plus','view:2d')
    expect(first).to_have_count(1)
    page.evaluate('lastMapTry=0')
    click(page,'mapNow')
    expect(first).to_have_count(1)
    assert page.evaluate(receipts)==1
    click(page,'tab:shield','tab:map')
    expect(first).to_have_count(0)
    assert page.evaluate('!routeVisible()&&showPath')
    click(page,'disconnect','restore','select:0','mapNow')
    expect(first).to_have_count(0)
    assert page.evaluate('frame.routeSeen&&!routeVisible()')
    page.evaluate("""()=>{
      snapshot.state='cleaning'
      testRun=2
      testScene.paths=[[[21,30],[24,32],[30,35]]]
    }""")
    click(page,'status')
    page.evaluate('lastMapTry=0')
    click(page,'mapNow','tab:shield','tab:map')
    second=page.locator('#art path[d^="M21 30L24 32L30 35"]')
    expect(second).to_have_count(1)
    assert page.evaluate(receipts)==1
    page.evaluate("snapshot.state='charging'")
    click(page,'status')
    expect(second).to_have_count(1)
    assert page.evaluate(receipts)==2
    click(page,'tab:shield','tab:map')
    expect(second).to_have_count(0)
    assert page.evaluate("testCalls.every(r=>['map','status','restore','select','disconnect','routeViewed'].includes(r.op))")


def firmware(page):
    """Fetch capabilities only on request. Hide unknown names and raw fields."""
    page.evaluate("""() => {
      snapshot.firmware='1.0'
      const channel=webkit.messageHandlers.openvacmap, original=channel.postMessage
      channel.postMessage=async request=>{
        if(request.op!=='capabilities')return original(request)
        testCalls.push(request)
        if(window.fail)return {ok:false,error:'Тайм-аут проверки'}
        if(window.slow)await new Promise(r=>window.finish=r)
        return {ok:true,features:['is_support_furniture','is_mop_path_supported','is_carpet_show_on_map',
          'is_support_clean_estimate','is_support_custom_dnd','is_order_segment_clean_supported',
          'is_support_quick_map_builder','<b>иная функция</b>'],other:'не выводить'}
      }
    }""")
    click(page,'restore','select:0','tab:shield')
    assert page.evaluate('testCalls.length===2')
    page.evaluate('window.fail=true')
    click(page,'capabilities')
    expect(page.locator('#modal')).to_contain_text('Тайм-аут проверки')
    page.evaluate('window.fail=false')
    click(page,'cancel','capabilities')
    expect(page.locator('#modal')).to_contain_text('Ковры на карте')
    expect(page.locator('#modal')).not_to_contain_text('иная функция')
    expect(page.locator('#modal')).not_to_contain_text('не выводить')
    inspect(page,'features')
    click(page,'cancel','capabilities','cancel')
    assert page.evaluate("testCalls.map(r=>r.op)")==['restore','select','capabilities','capabilities']
    assert page.evaluate('!writable&&!remote')
    click(page,'disconnect','restore','select:0','tab:shield')
    page.evaluate('window.slow=true')
    click(page,'capabilities')
    page.wait_for_function('()=>!!window.finish')
    page.evaluate("window.sessionClosed();finish()")
    flows['expect_start'](page)
    assert page.evaluate('capabilities===null&&!modal.open')


def service(page):
    """Reset only the selected part. Never retry after cancellation or a lost response."""
    page.evaluate("""()=>{
      snapshot.firmware='1.0'
      const channel=webkit.messageHandlers.openvacmap, original=channel.postMessage
      const stats={ok:true,brush:132,side:17,filter:62,sensor:14,resettable:['brush','side','filter','sensor'],count:61,area:2699,seconds:126000}
      channel.postMessage=async r=>{
        if(r.op==='maintenance'){testCalls.push(r);return structuredClone(stats)}
        if(r.op==='resetPart'){
          testCalls.push(r)
          if(r.part==='filter')return {ok:false,cancelled:true}
          if(r.part==='sensor')return {ok:false,error:'Нет подтверждения'}
          stats.resettable=stats.resettable.filter(p=>p!==r.part)
          stats[r.part]=300
          return {ok:true}
        }
        if(r.op==='homeOnly'){testCalls.push(r);return {ok:true}}
        return original(r)
      }
    }""")
    click(page,'restore','select:0','tab:care')
    for key in ('brush','side','filter','sensor'):
        expect(control(page,'resetPart:'+key)).to_be_enabled()
    inspect(page,'care')
    click(page,'resetPart:filter')
    assert page.evaluate('care.filter===62&&writable')
    click(page,'resetPart:brush')
    expect(control(page,'resetPart:brush')).to_be_disabled()
    assert page.evaluate('care.brush===300&&care.sensor===14')
    click(page,'resetPart:sensor')
    assert page.evaluate('care.sensor===14')
    expect(page.locator('#notice')).to_contain_text('Нет подтверждения')
    assert page.evaluate("testCalls.filter(r=>r.op==='resetPart').map(r=>r.part)")==['filter','brush','sensor']
    click(page,'tab:shield')
    inspect(page,'access')
    click(page,'enableRemote')
    assert page.evaluate('writable&&remote')
    click(page,'homeOnly')
    assert page.evaluate('writable&&!remote')
    assert page.evaluate("testCalls.slice(-2).map(r=>r.op)")==['enableRemote','homeOnly']
    click(page,'disable')
    assert page.evaluate('!writable&&!remote')
    page.evaluate("snapshot.state='cleaning'")
    click(page,'tab:map','status','tab:care')
    expect(control(page,'resetPart:side')).to_be_disabled()
    for w,h in [(1050,692),(430,900),(360,780)]:
        page.set_viewport_size(dict(width=w,height=h))
        inspect(page,f'care-{w}')
        click(page,'tab:shield')
        inspect(page,f'access-{w}')
        click(page,'tab:care')
    assert not page.evaluate("testCalls.some(r=>r.op==='start')")


def tracking(page):
    """The marker scales with zoom, moves with robot updates and survives a missing map."""
    page.evaluate(FLAT)
    page.evaluate("""() => {
      snapshot.state='cleaning'
      testScene.bot=[83,86]
      testScene.paths=[[[80,90],[83,86]]]
      const channel=window.webkit.messageHandlers.openvacmap, original=channel.postMessage
      channel.postMessage=async request=>{
        const reply=await original(request)
        if(request.op==='map'&&window.lost)return {ok:false,error:'Тайм-аут'}
        return reply
      }
    }""")
    click(page,'login','select:0','mapNow')
    pin=page.locator('[data-pin=robot]')
    diameter=lambda: pin.locator('circle').first.bounding_box()['width']
    first=diameter()
    assert 18<=first<=26,first
    page.evaluate("mapGesture({type:'zoom',delta:Math.log(5)})")
    page.wait_for_timeout(120)
    enlarged=diameter()
    assert first+7<enlarged<39,(first,enlarged)
    assert page.locator('#art [data-room="20"] text').bounding_box()['height']<26
    click(page,'center','follow')
    pressed(page,'follow')
    assert page.evaluate('zoom===2')
    page.evaluate("""()=>{testScene.bot=[110,91];testScene.paths[0].push([96,86],[110,91]);lastMapTry=0}""")
    page.wait_for_function('()=>testCalls.filter(r=>r.op==="map").length===2')
    page.wait_for_function("()=>document.querySelector('[data-pin=robot]').getAttribute('transform')==='translate(110 91)'")
    assert page.evaluate("""() => {
      const pin=document.querySelector('[data-pin=robot] circle').getBoundingClientRect()
      const view=document.querySelector('#viewport').getBoundingClientRect()
      return Math.hypot(pin.x+pin.width/2-view.x-view.width/2,pin.y+pin.height/2-view.y-view.height/2)<2
    }""")
    inspect(page,'follow')
    page.evaluate("mapGesture({type:'pan',dx:20,dy:5})")
    pressed(page,'follow',False)
    click(page,'center','view:3d')
    page.evaluate("window.lost=true;lastMapTry=0")
    expect(page.locator('.map-error')).to_be_visible()
    expect(pin).to_be_visible()
    assert page.evaluate('frame.mapId===null&&!mapDue()')
    page.evaluate("""() => {
      window.lost=false;testScene.bot=[96,77];testScene.paths=[[[96,77]]]
      lastMapTry=0;refreshAt=1
    }""")
    page.wait_for_function("()=>frame.scene.bot[0]===96")
    expect(page.locator('.map-error')).to_have_count(0)
    assert page.evaluate('angle===0&&view==="3d"&&frame.mapId!==null')
    click(page,'scope:zone')
    drag(page,(94,78),(142,98))
    assert page.evaluate("()=>{lastMapTry=0;return !!zone&&!mapDue()}")
    click(page,'clearZone','layers','autoMap','cancel')
    assert page.evaluate('!mapDue()&&!autoMap')
    assert all(r['op'] in ('login','select','map','status') for r in page.evaluate('testCalls'))


def interior(page):
    """Place furniture on the map grid without changing rooms or commands."""
    page.evaluate(FLAT)
    page.evaluate("""() => {
      const channel=window.webkit.messageHandlers.openvacmap, original=channel.postMessage
      const bits=new Uint8Array(Math.ceil(testScene.width*testScene.height/8))
      for(let y=97;y<135;y++)for(let x=156;x<192;x++){
        const i=(testScene.height-1-y)*testScene.width+x
        bits[i>>3]|=1<<(i&7)
      }
      testScene.carpet=btoa(String.fromCharCode(...bits))
      window.layoutKey='b'.repeat(32)
      channel.postMessage=async request=>{
        const response=await original(request)
        if(request.op==='map')response.layoutId=window.layoutKey
        return response
      }
    }""")
    click(page,'login','select:0','mapNow')
    expect(page.locator('[data-carpet=robot]')).to_have_count(1)
    click(page,'layers','carpet','path','cancel')
    expect(page.locator('[data-carpet=robot]')).to_have_count(0)
    click(page,'layers','carpet','cancel','decorate')
    for key,points in [('oak',[(31,73),(182,41),(168,114)]),('tile',[(105,53),(103,119),(135,117),(125,88)])]:
        click(page,'edit:'+key)
        for p in points:page.mouse.click(*point(page,*p))
    for key,p in [('rug',(41,80)),('sofa',(45,51)),('bed',(183,42)),('table',(116,51)),('desk',(175,121))]:
        click(page,'edit:'+key)
        page.mouse.click(*point(page,*p))
    assert page.evaluate('editor.draft.items.length')==5,page.evaluate('editor.draft')
    click(page,'edit:smaller')
    assert page.evaluate('editor.draft.items[4].w')==26
    click(page,'edit:larger')
    assert page.evaluate('editor.draft.items[4].w')==28
    for w,h in [(1050,692),(430,900),(360,780)]:
        page.set_viewport_size(dict(width=w,height=h))
        inspect(page,f'editor-plan-{w}')
        if w>=1050:
            assert page.evaluate("document.querySelector('#panel').scrollHeight<=document.querySelector('#panel').clientHeight+1")
    page.set_viewport_size(dict(width=1320,height=830))
    click(page,'edit:turn','edit:remove','edit:undo')
    assert page.evaluate('editor.draft.items[4].angle')==90
    click(page,'view:3d')
    inspect(page,'editor-plan')
    click(page,'edit:done')
    expect(page.locator('#art [id^="orb-fur-"]').first).to_have_count(1)
    inspect(page,'furnished')
    click(page,'view:2d')
    inspect(page,'furnished-2d')
    click(page,'layers','decor','cancel')
    expect(page.locator('#art [id^="orb-fur-"]')).to_have_count(0)
    click(page,'layers','decor','cancel')
    page.evaluate('lastMapTry=0')
    click(page,'mapNow')
    assert page.evaluate("currentLayout().items.length===5&&scope==='all'")
    page.evaluate("lastMapTry=0;layoutKey='c'.repeat(32)")
    click(page,'mapNow')
    expect(page.locator('#art [id^="orb-fur-"]')).to_have_count(0)
    assert page.evaluate("testCalls.map(r=>r.op)")==['login','select','map','map','map']
    page.evaluate("snapshot.state='cleaning'")
    click(page,'status')
    expect(control(page,'decorate')).to_have_count(0)
    page.evaluate("snapshot.state='idle'")
    click(page,'status')
    expect(control(page,'decorate')).to_be_visible()
    click(page,'decorate','edit:rug')
    page.mouse.click(*point(page,134,124))
    assert page.evaluate('editor.draft.items[0].w<=22')
    click(page,'edit:cancel')
    page.evaluate('window.sessionClosed()')
    assert page.evaluate('editor===null&&decor===null')


if __name__=='__main__':
    with sync_playwright() as pw:
        for engine in sys.argv[1:] or ('webkit','chromium'):
            with getattr(pw,engine).launch(headless=True) as browser:
                for scenario in (firmware,service,finished_route,route_visit,room_presets,presets,activity,interior,pause_pending_map,tracking,home_access,zone_gestures,zone_boundaries,continuity,access,deferred_actions,movement,preview):
                    flows['check'](browser,scenario)
    (DRAFTS/'interactive.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
    assert all(not any(entry[k] for k in ('overflow','gaps','clipped','contrast','modalGaps')) for entry in results.values())
