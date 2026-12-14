"""Check localization in real browser engines without an account or network."""
import json
from pathlib import Path
import runpy
import sys
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
flows = runpy.run_path(str(root/'tests/flows.py'))
sweep = Path(__file__).with_name('layout.js').read_text()
languages = ('ru','en','zh-Hans','de','es','fr','pt-BR','ar','hi','ja','bn','id')
measure = r"""()=>{
  const text=[],clipped=[]
  for(const node of document.querySelectorAll('body *:not(script,style,noscript,[data-language] option)')){
    if(node.getClientRects().length===0)continue
    for(const child of node.childNodes)if(child.nodeType===3)text.push(child.nodeValue)
    for(const attribute of ['aria-label','placeholder','title','alt'])text.push(node.getAttribute(attribute)||'')
    if(node.matches('button,h1,h2,h3,p,label,dialog[open],#panel,.status,.actions,.device,.connection,.account,.setting,.detailtop,.options,.maphead,.section-title,.mapfoot,nav,.metric,.welcome-card,.welcome-card *')
       &&node.offsetWidth>0&&node.scrollWidth>node.clientWidth+2)
       clipped.push(node.tagName+'.'+node.className+' '+(node.dataset.act||'')+' '+(node.scrollWidth-node.clientWidth))
  }
  const russian=language==='ru'?[]:text.filter(s=>/[А-Яа-яЁё]/.test(s))
  return {russian,clipped}
}"""
def run(engine,browser):
    reports={}
    page=browser.new_page(offline=True,reduced_motion="reduce")
    page.set_default_timeout(3900)
    errors=[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    page.on("request",lambda r: errors.append("сеть") if r.url.startswith(("http:","https:")) else None)
    page.add_init_script(script=flows['MOCK'])
    page.goto(flows['INDEX'].as_uri())
    page.evaluate("""()=>{
      robots[0].name='Roborock S8'
      snapshot.firmware='1.0'
      snapshot.tankAttached=true
      snapshot.mopAttached=false
      snapshot.rooms=[{id:16,name:'Room A'},{id:18,name:'Room B'}]
      window.list=[robots[0]]
      const channel=webkit.messageHandlers.openvacmap, original=channel.postMessage
      channel.postMessage=async data=>{
        if(data.op==='capabilities')return {ok:true,classicModes:true,mopRoutes:[300,301],modes:[1,2,3,4],features:['is_carpet_supported','is_set_child_supported','is_order_segment_clean_supported','is_support_floor_edit','is_multi_floor_supported']}
        if(data.op==='readCommand'){
          if(data.name==='GET_TIMER')return {ok:true,details:{'735':'1. 09:00 · По будням · вкл.'}}
          return {ok:true,details:{'Громкость':'76 %'}}
        }
        if(data.op==='maintenance')return {ok:true,brush:221,side:80,filter:100,sensor:15,count:3,area:60,seconds:3600,resettable:['brush','filter']}
        if(data.op==='history')return {ok:true,runs:[{start:1703000000,area:35,seconds:1500,complete:true,canMap:true}]}
        if(data.op==='recordMap')return {ok:true,start:data.start,scene:{...testScene,paths:[[[14,21],[14,60],[55,60]]]},archiveId:'a'.repeat(32),floor:1}
        return original(data)
      }
    }""")
    def act(key):
        page.evaluate("async key=>await handle(key)",key)
    def inspect(name):
        key=f'{code}-{width}-{name}'
        check=page.evaluate(measure)
        view=page.evaluate(sweep)
        for k in ('overflow','gaps','contrast'):
            check[k]=view[k]
        assert view['favicon']=='ok'
        reports[key]=check
        if engine=='webkit' and (width==1320 and code in ('en','zh-Hans','ar') and name in ('map','login','clean','access','error','cleaning') or
                                 width==360 and code in ('de','ar') and name=='map'):
            page.screenshot(path=root/f'drafts/lang-{key}.png')
    for code in languages:
        for width in (1320,360):
            page.set_viewport_size(dict(width=width,height=830))
            page.locator('select[data-language]').select_option(code)
            page.wait_for_function('lang=>document.documentElement.lang===lang',arg=code)
            inspect('login')
            act('restore')
            act('mapNow')
            inspect('map')
            if width==1320 and code!='ru':
                # Labels for all fields, dynamic schedules and connection errors.
                leaks=page.evaluate("""()=>{
                  const sample=['1. 09:00 · По будням · вкл.','Турбо · Низкая · Обычный',
                    'RR-SESSION-EXPIRED · Roborock отклонил сеанс. Войдите заново по коду из письма.',
                    'Карта №8','Комната 17','42 мин','130 × 100 ячеек'].map(deviceText)
                  const details={'Громкость':'76 %','Время':'12:00','Начало':'13:00','Конец':'14:00'}
                  for(const [name,item] of Object.entries(commandCatalog)){
                    sample.push(commandText(item.title.replace(' · изменить','')),commandText(item.note)||'')
                    if(item.fields)sample.push(commandForm(name,item,{},details))
                  }
                  return sample.filter(x=>/[А-Яа-яЁё]/.test(x))
                }""")
                assert not leaks,(code,leaks[:2])
            for key, name in [('pane:clean','clean'),('pane:robot','robot'),('profiles','profiles'),
                             ('pane:timers','schedule'),('fan','power'),('layers','layers')]:
                act(key)
                assert page.locator('dialog[open]').count(),(key,code)
                inspect(name)
                act('cancel')
            act('scope:rooms')
            act('room:16')
            inspect('rooms')
            for phase in ('idle','cleaning','paused','returning'):
                page.evaluate('phase=>{state.state=phase;updatePanel()}',phase)
                inspect(phase)
            page.evaluate("state.state='error';state.errorCode=5;updatePanel()")
            inspect('error')
            page.evaluate("state.state='manual';state.errorCode=0;state.local=false;updatePanel()")
            inspect('manual')
            page.evaluate("state.state='charging';state.local=true;updatePanel()")
            for key,name in [('history','history'),('care','care'),('shield','access')]:
                act('tab:'+key)
                inspect(name)
                if key=='history':
                    for op,selector in [('report','#report'),('heat','#record-canvas')]:
                        act(op)
                        assert page.locator('dialog[open] '+selector).is_visible(),(code,op)
                        inspect(op)
                        act('cancel')
            assert page.evaluate('live&&!writable&&!remote')
            # Changing language while the remote is open must preserve the session
            # and control permissions, and leave the owner's chosen name intact.
            page.evaluate("state.rooms[0].name='Мой зал';window.callCount=testCalls.length")
            page.locator('select[data-language]').select_option('ru' if code!='ru' else 'en')
            page.wait_for_function('previous=>language!==previous',arg=code)
            assert page.evaluate("state.rooms[0].name==='Мой зал'&&live&&!writable&&!remote&&testCalls.length===callCount")
            act('disconnect')
            assert page.evaluate('!live&&!state')
        print(engine,code,'done',flush=True)
    assert not errors,errors[:6]
    assert page.evaluate("testCalls.every(c=>['restore','select','map','status','disconnect'].includes(c.op))")
    (root/f'drafts/languages-{engine}.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2))
    failures={k:v for k,v in reports.items() if any(v.values())}
    print(engine,len(reports),'states, issues found in',len(failures),flush=True)
    page.close()
    return len(failures)

if __name__=='__main__':
    issues=0
    with sync_playwright() as pw:
        for engine in sys.argv[1:] or ('webkit','chromium'):
            with getattr(pw,engine).launch(headless=True) as browser:
                issues+=run(engine,browser)
    if issues:sys.exit(1)
