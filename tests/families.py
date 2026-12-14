"""Test login and controls across robot families with simulated offline responses."""
from pathlib import Path
import json
import runpy
import sys
from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[1]
tools = runpy.run_path(str(root / 'tests' / 'interactive.py'))
inspect, click, control = (tools[k] for k in ('inspect', 'click', 'control'))
check = tools['flows']['check']

def single(page):
    """The picker must never flash, even if other appliances are present."""
    page.evaluate("""() => {
      window.list=[robots[0],{index:4,model:'other',supported:false,vacuum:false,name:'Другая техника'}]
      window.chosenDialogs=0
      const old=HTMLDialogElement.prototype.showModal
      HTMLDialogElement.prototype.showModal=function(){
        chosenDialogs++
        return old.call(this)
      }
    }""")
    click(page,'login')
    expect(page.locator('#panel')).to_be_visible()
    assert page.evaluate('chosenDialogs===0&&!writable&&!remote')
    click(page,'disconnect','restore')
    assert page.evaluate("testCalls.map(c=>c.op)")==['login','select','disconnect','restore','select']
    assert page.evaluate('chosenDialogs===0&&!writable&&!remote')
    click(page,'disconnect')
    page.evaluate("window.list=[robots[0],robots[1]]")
    click(page,'restore')
    expect(control(page,'select:0')).to_be_visible()
    assert page.evaluate('chosenDialogs===1&&!writable')

def reconnect(page):
    """A selection failure keeps the session open and does not trigger a retry loop."""
    page.evaluate("window.list=[robots[0]];window.selectError='RR-STATUS-DEMO · Нет связи'")
    click(page,'login')
    expect(page.locator('#selection-result')).to_contain_text('RR-STATUS-DEMO')
    expect(control(page,'selectLocal:0')).to_be_enabled()
    page.evaluate('window.selectError=null')
    click(page,'select:0')
    assert page.evaluate("testCalls.map(c=>c.op)")==['login','select','select']
    assert page.evaluate('live&&!writable&&!remote')

def late_reply(page):
    """A reply after login cancellation must not open the remote."""
    page.evaluate("""()=>{
      window.list=[robots[0]]
      const handler=webkit.messageHandlers.openvacmap, original=handler.postMessage
      handler.postMessage=async data=>{
        const reply=await original(data)
        if(data.op==='select')await new Promise(r=>window.finishSelect=r)
        return reply
      }
    }""")
    click(page,'login')
    page.wait_for_function('()=>!!window.finishSelect')
    expect(page.locator('dialog[open]')).to_have_count(0)
    click(page,'endSession')
    page.evaluate("window.finishSelect()")
    expect(control(page,'restoreHome')).to_be_visible()
    assert page.evaluate('!live&&!choosing&&!writable&&!state&&!pending.length')

def login_home(page):
    """The code and Mac sign-in grant one-time access only to the specified index."""
    page.evaluate("""()=>{
      window.list=[robots[2]]
      const handler=webkit.messageHandlers.openvacmap, original=handler.postMessage
      handler.postMessage=async data=>{
        const result=await original(data)
        if(data.op==='login')result.homeIndices=window.wrong?[0]:[2]
        if(data.op==='select')result.homeControl=true
        return result
      }
    }""")
    click(page,'login')
    expect(control(page,'relock')).to_be_visible()
    assert page.evaluate("live&&writable&&!remote&&state.model==='roborock.vacuum.a15'")
    assert page.evaluate("testCalls.map(c=>c.op)")==['login','select','map']
    page.evaluate("window.wrong=true")
    click(page,'disconnect','login')
    assert page.evaluate("live&&!writable&&!remote&&testCalls.at(-1).op==='disable'")

def configure(page, code, family='v1', **override):
    page.evaluate("""({code,family,override})=>{
      const model='roborock.vacuum.'+code
      const spec=modelCatalog[model]
      const known=!!spec
      robots[0]={model,index:0,name:'Мой робот',protocol:family,vacuum:true,supported:true}
      window.list=[robots[0]]
      const v1=family==='v1', linked=known&&v1
      const hw={protocol:family,knownModel:known,settings:linked,presets:linked&&spec.waters.includes(202),
        map:linked,roomCleaning:linked,history:linked||known&&family==='q10',maintenance:linked||known&&family==='q7',
        fans:[],waters:[],...spec,...override}
      if(!v1)hw.ops=known?['start','stop','dock','pause','setFan','setWater',family==='q7'?'locate':'resume']:[]
      if(!known&&v1)hw.ops=['start','pause','stop','dock','locate']
      Object.assign(snapshot,{hardware:hw,fan:hw.fans[0]??null,water:hw.waters[1]??null,local:v1,
        rooms:[],floor:linked?1:null,area:v1?5:null,seconds:v1?48:null})
      const handler=webkit.messageHandlers.openvacmap, orig=handler.postMessage
      handler.postMessage=async request=>{
        if(request.op==='maintenance')return {ok:true,brush:221,side:80,filter:100,count:3,area:60,seconds:3600}
        if(request.op==='history')return {ok:true,runs:[{start:1703000000,area:35,seconds:1500,complete:true}]}
        return orig(request)
      }
    }""", dict(code=code,family=family,override=override))
    click(page,'restore')
    expect(page.locator('#panel')).to_be_visible()

def absent(page,*keys):
    for key in keys:
        expect(control(page,key)).to_have_count(0)

def legacy(page):
    configure(page,'s5',fans=[38,60,75,100],waters=[])
    absent(page,'water','profiles','newPreset')
    click(page,'fan')
    expect(control(page,'fan:38')).to_have_attribute('aria-pressed','true')
    absent(page,'fan:102','fan:108')
    click(page,'fan:60')
    assert page.evaluate("testCalls.find(c=>c.op==='setFan').value===60")
    inspect(page,'legacy')

def slider(page):
    configure(page,'a38',fans=[101,102,103,104],waters=[200,221,225,230,235,240,245,250],presets=False)
    absent(page,'profiles')
    click(page,'water')
    absent(page,'water:201')
    expect(control(page,'water:250')).to_be_visible()
    inspect(page,'water-slider')

def q7(page):
    configure(page,'sc05','q7')
    absent(page,'mapNow','scope:zone','scope:rooms','pane:robot','profiles','tab:history','start')
    for w in (360,1320):
        page.set_viewport_size(dict(width=w,height=810))
        inspect(page,'q7-'+str(w))
    click(page,'connectionOptions')
    absent(page,'enable','homeOnly','capabilities')
    inspect(page,'q7-access')
    click(page,'enableRemote','tab:map')
    expect(control(page,'start')).to_be_visible()
    click(page,'tab:care')
    absent(page,'resetPart:brush','pane:robot')
    expect(page.locator('#content')).to_contain_text('221')
    inspect(page,'q7-care')
    assert page.evaluate("testCalls.every(c=>['select','restore','enableRemote'].includes(c.op))")

def q10(page):
    configure(page,'ss07','q10')
    absent(page,'tab:care','locate','pane:timers','mapNow')
    click(page,'tab:history')
    absent(page,'pane:timers')
    inspect(page,'q10-history')
    click(page,'tab:shield','enableRemote','tab:map')
    page.evaluate("snapshot.state='paused'")
    click(page,'status')
    expect(control(page,'resume')).to_be_enabled()
    inspect(page,'q10')

def generic(page):
    configure(page,'newmodel')
    absent(page,'fan','water','pane:robot','profiles','mapNow','tab:care','tab:history')
    expect(control(page,'start')).to_be_enabled()
    inspect(page,'generic')

def unverified(page):
    configure(page,'ss99','q10')
    absent(page,'start','fan','water','pane:robot','profiles','mapNow','connectionOptions','tab:care','tab:history')
    click(page,'tab:shield')
    absent(page,'enableRemote','enable','capabilities')
    assert page.evaluate("!writable&&!remote")

def each_model(page):
    """Exercise sign-in and selection for every model code without granting control."""
    count = page.evaluate("""async()=>{
      let count=0
      for(const [model,spec] of Object.entries(modelCatalog)){
        const v1=spec.protocol==='v1'
        window.robots[0]={model,index:0,title:spec.title,name:spec.title,protocol:spec.protocol,vacuum:true,supported:true}
        window.list=[robots[0]]
        Object.assign(snapshot,{local:v1,floor:v1?2:null,rooms:[],fan:spec.fans[0]??null,water:spec.waters[0]??null,
          hardware:{...spec,knownModel:true,settings:v1,history:v1||spec.protocol==='q10',
            maintenance:v1||spec.protocol==='q7',roomCleaning:v1,presets:false,map:v1}})
        await handle('restore')
        if(!live||writable||remote||modal.open||state.model!==model||!document.querySelector('#panel')||
          state.hardware.protocol!==spec.protocol||document.querySelectorAll('button[data-act="mapNow"]').length!==Number(v1))
          throw Error(model)
        await handle('disconnect')
        if(live||state||choosing||writable||remote||pending.length)throw Error('disconnect '+model)
        count++
      }
      if(testCalls.map(c=>c.op).join(' ')!==Array(count).fill('restore select disconnect').join(' '))throw Error('calls')
      return count
    }""")
    assert count>150
    print('Simulated devices opened', count)

def sensors(page):
    page.evaluate("window.list=[robots[0]];Object.assign(snapshot,{tankAttached:true,mopAttached:false})")
    click(page,'restore','mapNow')
    page.wait_for_function('()=>!!frame')
    assert page.evaluate("""()=>{
      state.state='cleaning'
      const f=frame.scene, original=f.bot
      if(!currentRoom().includes('Зал')||currentRoom().includes('<b id'))return false
      for(const [x,name] of [[70,''],[133,'Кабинет'],[-1,''],[141,'']]){
        f.bot=[x,30]
        if(name?!currentRoom().includes(name):currentRoom()!=='')return false
      }
      f.bot=original
      frameTime-=31000
      if(currentRoom()!=='')return false
      frameTime=now();state.roomsStale=true
      if(currentRoom()!=='')return false
      state.roomsStale=false
      state.errorCode=5
      if(!robotError().includes('основная щётка'))return false
      state.hardware.protocol='q10'
      if(robotError().includes('щётка'))return false
      state.hardware.protocol='v1'
      state.errorCode=62000
      if(robotError().includes('щётка'))return false
      state.errorCode=0
      const parts=paneContent('clean')
      if(!parts.includes('Бак установлен')||!parts.includes('Держатель салфетки снят'))return false
      state.state='manual';state.local=false;remote=true
      if(!controls().includes('кнопку на корпусе')||controls().includes('data-act="stop"'))return false
      state.local=true
      return controls().includes('data-act="stop"')
    }""")

def catalogue(page):
    """Check the family of every known identifier and reject substitutions."""
    assert page.evaluate("""()=>Object.keys(modelCatalog).length>100&&Object.entries(modelCatalog).every(([model,spec])=>{
      const hw={...spec,knownModel:true}
      return supported(model,spec.protocol)&&!supported(model,'invalid')&&
        !!normalize({...snapshot,model,hardware:hw})&&!normalize({...snapshot,model,hardware:{protocol:'invalid'}})
    })""")

if __name__=='__main__':
    with sync_playwright() as pw:
        for engine in sys.argv[1:] or ('webkit','chromium'):
            with getattr(pw,engine).launch(headless=True) as browser:
                for scenario in (single,reconnect,late_reply,login_home,catalogue,each_model,sensors,legacy,slider,q7,q10,generic,unverified):
                    check(browser,scenario)
    results=tools['results']
    (root/'drafts/families.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
    assert all(not any(entry[k] for k in ('overflow','gaps','clipped','contrast','modalGaps')) for entry in results.values())
