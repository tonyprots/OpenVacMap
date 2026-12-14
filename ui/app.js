'use strict'
const $ = selector => document.querySelector(selector)
const main = $('#content'), modal = $('#modal'), note = $('#notice')
const bridge = window.webkit?.messageHandlers?.openvacmap
const tabs = localizedTable(()=>({map:loc('Карта'),history:loc('История'),care:loc('Уход'),shield:loc('Доступ')}))
const labels = localizedTable(()=>({idle:loc('В ожидании'),charging:loc('На зарядке'),cleaning:loc('Идёт уборка'),paused:loc('На паузе'),returning:loc('Едет на базу'),error:loc('Ошибка'),offline:loc('Нет связи'),other:loc('Уточните статус')}))
onLanguage(()=>Object.assign(labels,{manual:loc('Ручное управление'),target:loc('Едет к точке')}))
const fans = localizedTable(()=>({38:loc('Тихая'),60:loc('Стандартная'),75:loc('Турбо'),100:loc('Максимум'),
  101:loc('Тихая'),102:loc('Стандартная'),103:loc('Турбо'),104:loc('Максимум'),105:loc('Выключена'),106:loc('По комнатам'),108:loc('Макс+'),109:loc('Авто'),110:loc('Авто')}))
const water = localizedTable(()=>({200:loc('Выключена'),201:loc('Мягкая'),202:loc('Обычная'),203:loc('Интенсивная'),204:loc('По комнатам'),209:loc('Авто')}))
onLanguage(()=>{for(let i=1;i<=30;i++)water[220+i]=i+' '+loc('из 30')})
const hasFeature=key=>!live||state.hardware?.[key]===true
const cloudOnly=()=>live&&state.hardware?.protocol!=='v1'
const panelOnly=()=>live&&!state.direct&&!hasFeature('map')&&(cloudOnly()||!hasFeature('knownModel'))
const availableOp=op=>!live||(!Array.isArray(state.hardware?.ops)?!cloudOnly()&&hasFeature('knownModel'):state.hardware.ops.includes(op))
const selectableTab=k=>k==='history'?hasFeature('history'):k==='care'?hasFeature('maintenance'):Object.hasOwn(tabs,k)
function supported(model,family){
  if(typeof model!=='string'||!/^roborock\.vacuum\.[a-z0-9_-]{1,24}$/.test(model))return false
  if(Object.hasOwn(modelCatalog,model))return modelCatalog[model].protocol===family
  const prefix=/^roborock\.vacuum\.(ss|sc)\d{2,3}$/.exec(model)?.[1]
  return family===(prefix==='sc'?'q7':prefix==='ss'?'q10':'v1')
}
function modes(key){
  const hw=state.hardware||modelCatalog[state.model]||{}
  const levels=key==='fan'?hw.fans:hw.waters
  if(!Array.isArray(levels))return []
  const choices=key==='fan'?[38,60,75,100,101,102,103,104,108]:[200,201,202,203,221,225,230,235,240,245,250]
  return choices.filter(n=>levels.includes(n)&&(n!==200||state.water===200||
    (hw.fans?.includes(state.fan)&&state.water!==204&&state.water!==209)))
}
const clean = v => String(v ?? '').replace(/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g,'').slice(0,512)
const esc = v => clean(v).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[x])
const num = (v,places=1) => Number.isFinite(v) ? v.toLocaleString(language,{maximumFractionDigits:places}) : '—'
const clock = seconds => Number.isFinite(seconds)? (seconds<60 ? num(seconds,0)+` ${loc('с')}` : num(Math.round(seconds/60),0)+` ${loc('мин')}`) : '—'
const words = (n,one,two,five) => language!=='ru'?(new Intl.PluralRules(language).select(n)==='one'?one:five):n%100>=11 && n%100<=14 ? five : n%10===1?one:[2,3,4].includes(n%10)?two:five
const roomsCount = n => n+' '+words(n,loc('комната'),loc('комнаты'),loc('комнат'))
const now = () => Date.now()
let epoch=0, busy='', tab='map', live=false, writable=false, choosing=false, pending=[], state=null, demo=null
let frame=null, frameTime=0, lastRead=0, stale=false, history=null, care=null, failure='', autoMap=true
let readFailures=0, checkProfile=false
let remote=false, homeIndices=new Set(), openingRobot=''
let hideFinished=false
let accountWarning='', selectionError='', signInError='', localIndex=null
let view='2d', showPath=true, showLabels=true, focusMap=false, zoom=1, dx=0, dy=0, angle=0
let chosen=[], scope='all', passes=1, zone=null, chart='area', statusError='', mapError=''
let revision=0, statusFlight=null, waiting=false, pendingSince=0
let notifTimer, nextRead=0, lastMapTry=0, loginPending=false
const unavailable = () => live && (stale || ['offline','error','other'].includes(state.state))
const canZone = () => !!(live && hasFeature('map') && !state.direct && frame?.scene && state.floor===frame.floor &&
  typeof frame.mapId==='string' && /^[a-f0-9]{32}$/.test(frame.mapId))
const readyChoice = () => scope==='all' || (scope==='rooms' && chosen.length && !state.roomsStale && state.floor!==null) ||
   (scope==='zone' && zone && canZone())
const roomLabels = rooms => JSON.stringify(rooms.map(r=>[r.id,r.name]).sort((a,b)=>a[0]-b[0]))
const moving = () => ['cleaning','paused','returning','target','manual'].includes(state.state)
const fmtTime = t => new Date(t).toLocaleTimeString(language,{hour:'2-digit',minute:'2-digit'})
const badge = (text,name='') => `<span class="badge">${name?icon(name,16):''}${text}</span>`
const btn = (act,title,name,cls='',disabled=false,extra='') => `<button type="button" class="${cls}" data-act="${act}" ${disabled?'disabled':''} ${extra}>${name?icon(name):''}${title}</button>`
const tool = (act,name,title,disabled=false,cls='') => btn(act,'',name,'tool '+cls,disabled,`title="${title}" aria-label="${title}"`)
const metric = (name,val,unit,sym='') => `<div class="metric"><span>${sym?icon(sym,16):''}${name}</span><strong>${val}<small>${unit}</small></strong></div>`
function say(text,problem=false) {
  clearTimeout(notifTimer)
  note.textContent=text
  note.className=problem?'warn':''
  note.hidden=!text
  if(text) notifTimer=setTimeout(()=>{note.hidden=true},problem?8500:3200)
}
function resetChoice(target='all') {chosen=[]; scope=target; passes=1; resetZones(); revision++}
function resetZoom(){dx=0;dy=0;zoom=1;angle=0;pivot=null;stopFollowing()}
function clearPrivate(keepAccount=false) {
  resetJournal()
  resetCommands()
  clearInterior()
  personal=[];pickedPreset='';homeIndices.clear();openingRobot='';hideFinished=false;capabilities=null
  epoch++;busy='';pending=[];choosing=keepAccount;loginPending=false;live=false;writable=false;remote=false
  accountWarning=selectionError=signInError='';localIndex=null
  demo=state=null;frame=null;history=null;care=null;stale=false
  resetTracking();readFailures=0;checkProfile=false
  waiting=false;statusFlight=null;pendingSince=0
  showPath=showLabels=true;chart='area';abortDrag();resetZones(true)
  frameTime=lastRead=lastMapTry=nextRead=0;statusError=mapError=failure='';focusMap=false;tab='map';view='2d'
  delete document.body.dataset.busy
  main.removeAttribute('aria-busy')
  modal.close();modal.replaceChildren();say('');resetChoice();resetZoom();draw()
}
window.sessionClosed = () => {
  const signedIn=live||choosing||loginPending
  clearPrivate()
  if(signedIn)say(loc('Сеанс закрыт. Войдите снова, чтобы подключить робота.'))
}
async function disconnect(message=loc('Сеанс завершён. Сохранённый вход не изменился. Уборка продолжится.')) {
  clearPrivate()
  try {
    const result=await bridge?.postMessage({op:'disconnect'})
    if(!result?.ok)return say(clean(deviceText(result?.error)||loc('Закрытие сеанса не подтверждено. Закройте приложение.')),true)
  } catch {return say(loc('Закрытие сеанса не подтверждено. Закройте приложение.'),true)}
  say(message)
}
async function call(op,body={}) {
  if(!bridge || busy) return null
  if(state?.direct && (op==='enableRemote'||op==='map'))return null
  const ticket=epoch
  busy=op
  if(op==='setProfile')updatePanel()
  document.body.dataset.busy=op
  if(!['status','map'].includes(op))$('#work')?.removeAttribute('hidden')
  main.setAttribute('aria-busy','true')
  try {
    const result = await bridge.postMessage({op,...body})
    if(ticket!==epoch) return null
    if(result?.disconnected) {
      clearPrivate();say(clean(deviceText(result.error))||loc('Сеанс завершён.'),true);return null
    }
    if(result?.cancelled===true&&result.ok===false&&['start','goTo','writeCommand','resume','dock','locate','setFan','setWater','setProfile','resetPart'].includes(op))return {cancelled:true}
    if(result?.ok!==true) throw new Error(result?.error || result?.message || loc('Нет ответа от робота.'))
    return result
  } catch(e) {
    if(ticket===epoch) {
      const msg=clean(deviceText(e.message) || loc('Проверьте подключение.'))
      if (op==='map') mapError=msg
      else if(op==='status'){stale=true;statusError=msg}
      else if(['history','maintenance'].includes(op))failure=msg
      if(op==='login'||op==='restore'||op==='restoreHome') signInError=msg
      else if(op==='select'||op==='selectLocal'||op==='devices') {
        if(op==='select'&&pending.some(d=>d.index===body.index&&d.protocol==='v1')&&/^RR-(?:MQTT|STATUS|LOCAL)-[A-Z0-9-]+(?:\s|$)/.test(msg))localIndex=body.index
        selectionFailed(msg)
      }
      else if(['recordMap','capabilities','readCommand','writeCommand'].includes(op))return {issue:msg}
      else if(!['map','status'].includes(op)) say(msg,true)
    }
    return null
  } finally {
    if(ticket===epoch){
      busy=''
      if(op==='setProfile')updatePanel()
    }
    if(!busy) {
      delete document.body.dataset.busy
      $('#work')?.setAttribute('hidden','')
      main.removeAttribute('aria-busy')
    }
  }
}
function normalize(s) {
  if((s.direct!==undefined&&typeof s.direct!=='boolean') ||
      (live && (s.direct===true)!==(state.direct===true)) || (s.direct && s.local!==true))return null
  if (!supported(s.model,s.hardware?.protocol) || (live && (s.model!==state.model||s.hardware.protocol!==state.hardware.protocol)) || typeof s.state!=='string' ||
      typeof s.local!=='boolean' || !Object.hasOwn(labels,s.state)|| !Array.isArray(s.rooms) || !Number.isInteger(s.battery) ||
      s.battery<0 || s.battery>100 || !(s.floor===null||Number.isInteger(s.floor))) return null
  const rooms=s.rooms.filter(r=>Number.isInteger(r?.id)&&r.id>0&&r.id<=63)
    .map(r=>({id:r.id,name:(!s.hardware.generatedRooms?.includes(r.id)&&clean(r.name))||`${loc('Комната')} `+r.id}))
  if (new Set(rooms.map(r=>r.id)).size!==rooms.length) return null
  const fan=Number.isInteger(s.fan)&&Object.hasOwn(fans,s.fan)?s.fan:null
  const title=modelCatalog[s.model]?.title||clean(s.title||s.model)
  return {...s,rooms,fan,title,water:Number.isInteger(s.water)&&Object.hasOwn(water,s.water)?s.water:null}
}
function setStatus(s) {
  const update=normalize(s)
  if(!update) {stale=true;statusError=loc('Робот вернул неполные данные. Обновите состояние.');return false}
  if(live && update.state==='offline') {
    stale=true;statusError=loc('Робот не в сети. Показываю последние данные.')
    return false
  }
  const floorChanged=live && update.floor!==state.floor
  const listChanged=live && (roomLabels(update.rooms)!==roomLabels(state.rooms)||
    update.rooms.some(r=>update.roomRefs?.[r.id]&&state.roomRefs?.[r.id]&&update.roomRefs[r.id]!==state.roomRefs[r.id]))
  if(live&&state.firmware!==update.firmware)resetCommands()
  if(floorChanged) {
    editor=null
    if(frame&&(update.floor===null||frame.floor===update.floor)){
      frame.mapId=null
      mapError=update.floor===null?loc('Номер этажа пока неизвестен. Показываю последний план.'):
        autoMap?loc('Проверяю карту этажа…'):loc('Показываю последний план. Обновите карту, чтобы выбрать зону.')
    }else{
      frame=null;frameTime=0;mapError='';resetZoom();focusMap=false
    }
    if(update.floor!==null)queueMap()
  }
  if(floorChanged || (listChanged && scope==='rooms')) {
    abortDrag()
    if(floorChanged)resetZones(true)
    resetChoice(scope)
    if(modal.open)cancel()
    if(scope!=='all')say(floorChanged?loc('Проверьте этаж и выберите участок заново.'):
      loc('Список комнат изменился. Выберите комнаты заново.'),true)
  }
  if(live&&state.state!==update.state&&[state.state,update.state].some(k=>['cleaning','returning','target','manual'].includes(k)))queueMap()
  // Hide the previous route while waiting for the first map of a new run.
  if(live&&(hideFinished||routeViewedBefore())&&frame?.floor===state.floor&&state.floor===update.floor&&
     ['idle','charging'].includes(state.state)&&['cleaning','paused','returning'].includes(update.state)&&
     hasRoute(frame?.scene?.paths))retireRoute()
  if(live){observeRouteStatus(update);observeRun(update)}
  state=update;lastRead=now();readFailures=0;checkProfile=false
  pendingSince=!state.local && state.localPending ? pendingSince || lastRead : 0
  const probing=pendingSince && lastRead-pendingSince<26000
  nextRead=lastRead+(state.local?15000:probing?6000:writable&&!remote?10000:moving()?18000:30000)
  stale=false;statusError='';return true
}
function status() {
  if(statusFlight)return statusFlight
  if(!live || busy)return
  const token=epoch, couldDecorate=canDecorate(), visible=routeVisible(), clearable=canClearRoute()
  // After the mode is explicitly checked, allow another read even after a transient error.
  checkProfile=false
  statusFlight=call('status').then(response=>{
    if(token!==epoch||!live)return
    const previous=state
    if(response)setStatus(response)
    if(stale){
      readFailures++
      nextRead=now()+Math.min(60000,8000*2**Math.min(3,readFailures-1))
    }
    const sameMap=previous.floor===state.floor && roomLabels(previous.rooms)===roomLabels(state.rooms)
    if(editor&&moving()){editor=null;draw();say(loc('Робот поехал. «OpenVacMap» отменила правки в редакторе обстановки.'))}
    else if(tab==='map' && sameMap && couldDecorate===canDecorate()&&visible===routeVisible()&&clearable===canClearRoute()){
      updatePanel()
      trackDisplayedRoute()
    }
    else draw()
  }).finally(()=>{if(token===epoch)statusFlight=null})
  return statusFlight
}
function connect(){
  if(live)return
  if(choosing)return showDevices()
  if(demo)return clearPrivate()
  dialog(loc('О подключении'),bridge?
    `<p>${loc('Для первого входа выберите «Войти через Roborock». Введите почту и код из письма в окне macOS. Вход можно сохранить на этом Mac. Его защитит Secure Enclave.')}</p>
    <p>${loc('Если вход сохранён, выберите просмотр или управление дома. Подтвердите вход через Touch ID или пароль Mac. Если в аккаунте один робот, пульт откроется сразу. Если их несколько, выберите нужный.')}</p>
    <p>${loc('Вход и карта работают через серверы Roborock. Управление через интернет включается отдельно.')}</p>
    ${btn('forgetLogin',loc('Забыть сохранённый вход'),'lock','soft')}`:
    `<p>${loc('Для подключения к Roborock откройте «OpenVacMap» на Mac. В браузере доступно только демо.')}</p>`)
}
function openDemo(){
  if(choosing||live||busy||loginPending)return
  clearPrivate()
  demo=createDemo()
  state=demo.status
  draw()
}
function accountDevices(result,home=false){
  const entries=Array.isArray(result.devices)?result.devices:[]
  const seen=new Set(), duplicates=new Set()
  for(const d of entries){
    if(seen.has(d?.index))duplicates.add(d?.index)
    seen.add(d?.index)
  }
  pending=entries.map(d=>{
    const index=d?.index, model=d?.model
    const allowed=d?.supported===true && d.vacuum===true && supported(model,d.protocol) && Number.isInteger(index) &&
      index>=0 && index<=65535 && !duplicates.has(index)
    const modelId=typeof model==='string'&&/^roborock\.[a-z0-9_-]{1,24}\.[a-z0-9_-]{1,24}$/.test(model)?model:''
    const title=(modelId&&modelCatalog[modelId]?.title)||clean(d?.title||modelId||loc('Модель неизвестна'))
    return {index,model,allowed,title,protocol:d?.protocol,vacuum:d?.vacuum!==false,name:clean(d?.name||title),
      modelId:!allowed&&modelId!==title?modelId:'',
      reason:allowed?'':clean(deviceText(d?.reason)||loc('Подключение этой модели недоступно.'))}
  })
  homeIndices.clear()
  if(home&&result.complete===true&&Array.isArray(result.homeIndices)){
    for(const d of pending)if(d.allowed&&d.protocol==='v1'&&result.homeIndices.includes(d.index))homeIndices.add(d.index)
  }
  accountWarning=clean(deviceText(result.warning))
  selectionError='';localIndex=null
  choosing=true
}
function showDevices(progress=''){
  if(!choosing)return
  const fallback=!progress && pending.find(d=>d.allowed&&d.index===localIndex)
  const hint=progress||selectionError?'':!pending.length&&accountWarning?
    loc('Вы вошли в Roborock. Список можно обновить без нового кода.'):!pending.length?
    loc('В аккаунте нет устройств. Проверьте, что робот виден в приложении Roborock, и обновите список.'):
    homeIndices.size?loc('Выберите пылесос. Управление по Wi-Fi включится для выбранного робота, если он поддерживает прямое подключение.'):
    pending.some(d=>d.allowed)?loc('Выберите робота для просмотра. Управление потребует отдельного разрешения.'):
    loc('Нет доступных пылесосов. Проверьте список устройств в приложении Roborock.')
  dialog(loc('Выберите робота'),`
    ${hint?`<p>${hint}</p>`:''}
    ${accountWarning?`<p role="status">${esc(accountWarning)}</p>`:''}
    ${pending.map(d=>{
      const details=[d.title!==d.name?d.title:'',d.modelId!==d.name?d.modelId:'',d.reason].filter(Boolean)
      if(homeIndices.has(d.index))details.push(loc('Управление по Wi-Fi'))
      else if(d.allowed&&d.protocol!=='v1')details.push(loc('Только через Roborock'))
      const label=`<span>${esc(d.name)}${details.map(info=>`<small>${esc(info)}</small>`).join('')}</span>`
      return d.allowed?btn('select:'+d.index,label+icon('next',16),'robot','row account-row',!!progress):
        `<div class="unsupported account-row">${icon('robot')}${label}</div>`
    }).join('')}
    <p id="selection-result" role="${selectionError?'alert':'status'}" class="${selectionError?'error':''}">${esc(progress||selectionError)}</p>
    ${fallback?`<p>${loc('Для «')}${esc(fallback.name)}${loc('» можно указать IP-адрес в окне macOS. Подключите Mac и робота к одной сети Wi-Fi. Карта и управление вне дома будут недоступны.')}</p>
      ${btn('selectLocal:'+fallback.index,loc('Подключить по IP'),'wifi','primary')}`:''}
    <div class="actions">${btn('devices',loc('Обновить список'),'refresh','soft',!!progress)}${btn('disconnect',loc('Завершить сеанс'),'exit','textbtn')}</div>`)
  if(selectionError)$('#selection-result').scrollIntoView({block:'nearest'})
}
function selectionFailed(msg){
  homeIndices.clear()
  const automatic=!!openingRobot
  openingRobot=''
  selectionError=msg
  if(automatic)draw()
  if(modal.open||automatic)showDevices()
  else say(msg,true)
}
async function signIn(op){
  if(!bridge || busy || live || choosing)return
  clearPrivate()
  loginPending=true
  draw()
  const token=epoch
  const result=await call(op)
  if(token!==epoch)return
  loginPending=false
  if(!result)return draw()
  accountDevices(result,op!=='restore')
  const robots=pending.filter(d=>d.vacuum)
  if(result.complete===true&&robots.length===1&&robots[0].allowed)return select(robots[0].index,false,true)
  draw()
  showDevices()
}
async function refreshDevices(){
  if(!live&&!choosing)return
  clearPrivate(true)
  showDevices(loc('Обновляю список устройств…'))
  const result=await call('devices')
  if(!result||!choosing)return
  accountDevices(result)
  draw()
  if(modal.open)showDevices()
}
async function select(index,direct=false,automatic=false){
  const device=pending.find(d=>d.allowed&&d.index===index)
  if(!choosing||!device||(!automatic&&!modal.open))return
  if(direct&&localIndex!==index)return
  if(!direct)localIndex=null
  selectionError=''
  const token=epoch
  if(automatic){openingRobot=device.name;draw()}
  else showDevices(`${loc('Жду ответа от')} `+device.title+'…')
  const home=!direct&&homeIndices.has(index)
  const response=await call(direct?'selectLocal':'select',{index})
  if(token!==epoch||!response||!choosing)return
  const granted=home&&homeIndices.has(index)&&response.homeControl===true
  homeIndices.clear()
  if(response.homeControl===true&&!granted&&!await revokeHome())return
  if(response.model!==device.model||response.hardware?.protocol!==device.protocol||(response.direct===true)!==direct||!setStatus(response)){
    if(granted&&!await revokeHome())return
    return selectionFailed(loc('Проверить модель и состояние не удалось. Выберите робота ещё раз.'))
  }
  personal=readPresets(response.presets)
  hideFinished=response.hideFinished===true
  const notice=accountWarning
  openingRobot=accountWarning=selectionError='';localIndex=null
  pending=[];choosing=false;modal.close();modal.replaceChildren()
  live=true;writable=granted;remote=false;view='2d';tab='map';focusMap=false;autoMap=true
  draw()
  if(granted&&hasFeature('map')){mapWanted=true;void getMap()}
  if(home&&!granted)say(loc('Открыт просмотр. Для первой команды Mac запросит разрешение.'))
  else if(notice)say(notice)
}
function networkOptions(){
  if(cloudOnly())return handle('tab:shield')
  nextRead=Math.min(nextRead,now()+8000)
  say(state.direct?loc('Ищу пылесос по Wi-Fi. Команда не отправлена.'):
    loc('Команда не отправлена. Ищу робота по Wi-Fi. Если вы не дома, откройте «Доступ».'),true)
}
async function unlock(remoteAccess=false){
  if(!live || busy || (remoteAccess ? remote || state.direct || stale : writable || !state.local))return false
  const token=epoch, previous=revision
  const result=await call(remoteAccess?'enableRemote':'enable')
  if(!result || token!==epoch || previous!==revision || !live)return false
  writable=true;remote=remoteAccess
  draw()
  return true
}
async function action(op,body={},stillValid=()=>true) {
  if(busy||drag||!availableOp(op))return
  if(!live) {
    if(!demo)return
    demo.command(op,body)
    if(op==='locate')say(loc('В деморежиме робот не подаёт сигнал.'))
    if(op==='start') resetChoice()
    draw();return true
  }
  const token=epoch, choice=revision, floor=state.floor, original=state.state
  const safeStop=['pause','stop'].includes(op)
  const current=()=>live && !drag && epoch===token && revision===choice && state.floor===floor && tab==='map' && stillValid() &&
    (safeStop || (!unavailable() && state.state===original && (op!=='start'||readyChoice())))
  if(!current())return
  if(!remote&&!state.local) {
    await status()
    if(!current())return
    if(!state.local)return networkOptions()
  }
  if(!writable && !await unlock())return
  if(!current()||!writable)return
  if(!safeStop && now()-lastRead>35000){
    await status()
    if(token!==epoch)return
    if(op!=='setProfile'||!current()||!writable)return say(loc('Данные обновились. Проверьте выбор.'),true)
  }
  const estimate=op==='start'&&history?planEstimate().seconds:null
  const done=await call(op,body)
  if(!live || token!==epoch || done?.cancelled)return
  if(body.scope==='zone' && frame){
    frame.mapId=null;resetZones();revision++
  }
  if(done) {
    if(op==='start'){
      startedPlan=estimate?{time:now(),total:estimate,floor,elapsed:0,active:false}:null
      resetChoice(scope)
    }
    say(op==='setProfile'?(done.unchanged?loc('Робот уже в этом режиме.'):loc('Режим изменён. Уборка не запускалась.')):loc('Команда принята.'))
  }
  checkProfile=op==='setProfile'&&!done
  stale=true;statusError=checkProfile?loc('Проверьте настройки перед запуском.'):''
  nextRead=now()+1550
  if(op==='start'||op==='dock'||op==='resume'||body.scope==='zone')queueMap()
  draw()
  setTimeout(()=>{if(token===epoch && !checkProfile&&!busy && nextRead<=now()&&!modal.open&&!drag)status()},1600)
  return !!done
}
function header() {
  $('#head').innerHTML=`<div class="brand"><svg aria-hidden="true" viewBox="0 0 36 36" width="34" height="34"><circle cx="18" cy="18" r="13.5" fill="none" stroke="#1b5bca" stroke-width="4"/><circle cx="23" cy="13" r="4.3" fill="#1b5bca"/><path d="M4 23Q17 31 32 14" stroke="#1b5bca" stroke-width="2" fill="none"/></svg>${loc('OpenVacMap')}</div>
    <nav aria-label="${loc('Разделы')}">${Object.entries(tabs).filter(([k])=>selectableTab(k)).map(([k,name])=>btn('tab:'+k,k==='map'&&panelOnly()?loc('Пульт'):name,k,'navbtn',false,tab===k?'aria-current="page"':'')).join('')}</nav>
    <div class="account"><span id="work" role="status" aria-label="${loc('Запрос')}" ${busy&&!['status','map'].includes(busy)?'':'hidden'}></span>
      ${live?writable?btn('relock',loc('В режим просмотра'),'lock','soft',false,`title="${loc('Отключить команды на Mac. Уборка продолжится.')}"`):badge(loc('Просмотр'),'lock'):badge(loc('Деморежим'))}
      ${live?tool('disconnect','exit',loc('Завершить сеанс')):btn('exitDemo',loc('Выйти из демо'),'exit','connect')}</div>`
}
function mapArt() {
  const options={selected:editor?[]:chosen,view,showLabels,showPath:!editor&&routeVisible(),angle,
    zone:editor?null:zone,fixed:editor?[]:fixedZones,activeZoneIndex:editor?0:activeZoneIndex,
    zoom,zoning:!editor&&scope==='zone',showCarpet,
    decor:editor?{...editor.draft,selected:editor.selected}:showDecor?currentLayout():null}
  if(!live) return window.floorPlan({...options,progress:state.progress,active:state.state!=='charging',itinerary:state.itinerary})
  if(state.direct)return `<div class="empty">${icon('wifi',42)}<h2>${loc('Подключение по IP')}</h2>
    <p>${loc('Подключите Mac и пылесос к одной сети Wi-Fi. Карта и управление вне дома недоступны.')}${state.rooms.length?` ${loc('Комнаты можно выбрать в списке на пульте.')}`:''}</p>
    <p>${loc('Чтобы вернуть карту, откройте «Доступ», нажмите «Сменить робота» и выберите его в списке.')}</p>
    ${btn('connectionOptions',loc('Открыть доступ'),'shield','soft')}</div>`
  if (!frame) return `<div class="empty">${icon('map',42)}<h2>${state.floor===null?loc('Карта недоступна'):loc('Карта Roborock')}</h2>
      <p>${state.floor===null?loc('Робот пока не передал номер карты. Проверю ещё раз.'):
        busy==='map'?loc('Получаю план из Roborock…'):loc('Карта загружается через интернет и остаётся в памяти до выхода.')}</p>
      ${state.floor!==null?btn('mapNow',busy==='map'?loc('Загружаю…'):loc('Загрузить карту'),'cloud','soft',busy==='map'):''}</div>`
  if(frame.scene && window.devicePlan) {
    try {
      const svg=window.devicePlan({...options,scene:frame.scene,rooms:state.rooms})
      if(svg) return svg
    } catch {}
    frame.scene=null;view='2d';resetZones(true);revision++
  }
  return `<img alt="${loc('Карта из Roborock')}" src="data:image/png;base64,${frame.png}">`
}
function renderMap(){
  const art=mapArt(), hasMap=!live || !!frame, canChange=!live || !!frame?.scene
  const zoning=!editor&&scope==='zone'&&canZone()
  const capture=new Date(frameTime).toLocaleTimeString(language,{hour:'2-digit',minute:'2-digit',second:'2-digit'})
  const caption=state.direct?loc('По IP · без карты'):live?(frame?`${loc('Карта на')} `+capture:''):loc('Демонстрационный маршрут')
  return `<section class="canvas" aria-label="${loc('План квартиры')}">
    <div class="maphead"><h1>${editor?loc('Мой план'):zoning?loc('Выбор зоны'):live?loc('Карта уборки'):loc('Моя квартира')}</h1>
    <div class="tools">${!editor&&!zoning&&canDecorate()?btn('decorate',loc('Обстановка'),'sofa','decorate'):''}
      ${canChange?`<div class="segment">${['2d','3d'].map(v=>btn('view:'+v,v.toUpperCase(),'','',false,'aria-pressed="'+(view===v)+'"')).join('')}</div>`:''}
      ${hasMap&&!editor?tool('layers','layers',loc('Слои карты')):''}
      ${hasMap&&!editor?tool('focus',focusMap?'close':'expand',focusMap?loc('Показать пульт'):loc('Карта во всё окно')):''}</div></div>
    <div id="viewport" class="${zoning?'zoning':hasMap?'movable':''}"><div id="art" style="transform:${artTransform()}">${art}</div></div>
    <div class="mapfoot"><div class="caption">${live&&frame&&!editor?tool('mapNow','refresh',loc('Обновить карту'),state.floor===null):''}<span>${caption}</span></div>
      ${!editor&&!zoning&&(frame?.scene?.bot||canClearRoute())?`<div class="tools route-tools">
        ${canClearRoute()?btn('clearRoute',loc('Убрать маршрут'),'path','clear-route',false,`title="${loc('Убрать линию с карты до следующей уборки. История сохранится.')}"`):''}
        ${frame?.scene?.bot?btn('follow',loc('К роботу'),'robot','follow',false,
          `aria-pressed="${following}" title="${loc('Удерживать робота в центре карты')}"`):''}</div>`:''}
      ${hasMap?`<div class="tools">${tool('minus','minus',loc('Отдалить'),zoom<=1)+tool('plus','plus',loc('Приблизить'),zoom>=5)+
        tool('rotate','rotate',loc('Повернуть на 90°'))+tool('center','center',loc('Вернуть исходный вид'))}</div>`:''}</div>
    ${mapError?`<p class="map-error">${esc(mapError)}</p>`:''}
  </section>`
}
function row(name,text,act,symbol,disabled=false) {
  return btn(act,`<span>${name}</span><span class="after">${text}</span>${icon('next',16)}`,symbol,'row setting',disabled)
}
function controls(){
  const s=state.state, locked=unavailable()
  if(cloudOnly()&&!hasFeature('knownModel'))return ''
  if(cloudOnly()&&!remote)return btn('connectionOptions',loc('Выбрать доступ'),'shield','primary')
  if(s==='manual'&&!state.local)return '<p class="warning" role="status">'+loc('Чтобы остановить робота в ручном режиме, нажмите кнопку на корпусе или подключите Mac к той же сети Wi-Fi, что и робот.')+'</p>'
  if(s==='manual'||s==='target')return btn('stop',loc('Остановить'),'stop','primary')+
    (s==='manual'&&state.local?btn('pane:drive',loc('Управлять'),'robot','soft'):'')
  const ready=['charging','idle'].includes(s)
  const startTitle=scope==='all'?loc('Начать уборку'):scope==='zone'?(!zone?loc('Выделите зону'):fixedZones.length?loc('Убрать зоны'):loc('Убрать зону')):
    chosen.length?`${loc('Убрать')} `+chosen.length+' '+words(chosen.length,loc('комнату'),loc('комнаты'),loc('комнат')):loc('Выберите комнаты')
  const mainAction=s==='cleaning'&&availableOp('pause')?btn('pause',loc('Пауза'),'pause','primary'):
    s==='paused'?(availableOp('resume')?btn('resume',loc('Продолжить'),'play','primary',locked):''):
    s==='returning'&&availableOp('stop')?btn('stop',loc('Остановить'),'stop','primary'):
    availableOp('start')?btn('start',startTitle,'play','primary',!ready||locked||!readyChoice()):''
  const dock=availableOp('dock')&&!['returning','charging'].includes(s)?btn('dock',loc('На базу'),'dock','soft',locked):''
  const stop=availableOp('stop')&&['cleaning','paused'].includes(s)?
    (mainAction?tool('stop','stop',loc('Завершить уборку'),false,'soft'):btn('stop',loc('Завершить уборку'),'stop','primary')):''
  return mainAction+stop+dock
}
function zoneDetails(){
  if(state.floor===null)return `<p class="hint">${loc('Подожду, пока робот подтвердит этаж.')}</p>`
  if(!frame)return `<p class="hint">${loc('Загрузите карту, чтобы выделить участок.')}</p>`
  if(!canZone()){
    if(frame.scene&&autoMap&&refreshAt)return `<p class="hint">${loc('Обновляю план для следующей зоны…')}</p>`
    return `<p class="hint">${frame.scene?loc('Для новой зоны нужна свежая карта.'):loc('На снимке без сетки нельзя выделить зону.')}</p>${btn('refreshZone',loc('Обновить карту'),'refresh','soft')}`
  }
  return zoneControls()
}
function destinations() {
  const keys=['all']
  if(hasFeature('roomCleaning')||state.roomsStale)keys.push('rooms')
  if(live&&hasFeature('map')&&!state.direct&&state.floor!==null)keys.push('zone')
  if(keys.length===1)return ''
  const names={all:loc('Вся квартира'),rooms:loc('Комнаты'),zone:loc('Зона')}
  const select=keys.map(k=>btn('scope:'+k,names[k],'','',false,'aria-pressed="'+(scope===k)+'"')).join('')
  let content=''
  if(scope==='zone')content=zoneDetails()
  if(scope==='rooms'){
    const rooms=state.rooms.map(r=>btn('room:'+r.id,
      `<span class="cut">${esc(r.name)}</span><span class="square">${chosen.includes(r.id)?icon('check',15):''}</span>`,
      '','row room',false,`aria-pressed="${chosen.includes(r.id)}" title="${esc(r.name)}"`)).join('')
    content=(state.roomsStale?`<p class="hint">${loc('Пока список обновляется, уборку по комнатам запустить нельзя.')}</p>`:'')+
      (rooms?`<div class="selection">${rooms}</div>`:state.roomsStale?'':`<p class="hint">${loc('Робот не передал список комнат для этой карты.')}</p>`)
  }
  const repeat=(scope==='rooms'&&state.rooms.length)||(scope==='zone'&&canZone())
  return `<section class="group"><div class="section-title"><h3>${moving()?loc('Следующая уборка'):loc('Где убрать')}</h3>
    ${live&&hasFeature('settings')&&scope==='rooms'&&roomsReady()&&(!capabilities||roomOptions())?btn('pane:rooms',loc('Настроить комнаты'),'tune','textbtn'):''}</div>
    <div class="options">${select}</div>${content}
    ${repeat?`<div class="section-title repeat">${loc('Проходы')}<div class="tools">${[1,2,3].map(n=>btn('passes:'+n,n+'×','','tool',false,'aria-pressed="'+(passes===n)+'"')).join('')}</div></div>`:''}
    </section>`
}
function settingsRows(){
  const preset=hasFeature('presets')?
    '<div class="preset-entry">'+row(loc('Пресеты'),busy==='setProfile'?loc('Применяю…'):esc(currentProfile()),'profiles','tune')+
    tool('newPreset','plus',loc('Создать пресет'))+'</div>':''
  const extra=live&&hasFeature('settings')
  const rows=preset+(extra?row(loc('Режим уборки'),cleaningLabel(),'pane:clean','layers'):'')+
    (modes('fan').length&&availableOp('setFan')?row(loc('Мощность'),fans[state.fan]||loc('Нет данных'),'fan','fan',unavailable()||!fans[state.fan]):'')+
    (modes('water').length&&availableOp('setWater')?row(loc('Влажная уборка'),water[state.water]||loc('Нет данных'),'water','water',unavailable()||!water[state.water]):'')+
    (extra&&(!preset&&!state.direct)?row(loc('Сценарии Roborock'),'','pane:scenes','cloud'):'')+
    (extra?row(loc('Расписание'),'','pane:timers','calendar'):'')
  return rows?`<section aria-label="${loc('Настройки уборки')}" class="group settings">`+rows+'</section>':''
}
function currentRoom(){
  if(!live||stale||state.roomsStale||mapError||!frame?.scene||!frame.mapId||
    !Number.isInteger(state.floor)||state.floor!==frame.floor||now()-frameTime>30000||
    !['cleaning','returning','target','manual','paused','error'].includes(state.state))return ''
  const segment=window.robotSegment(frame.scene)
  const room=state.rooms.find(r=>r.id===segment)
  return room?' · <bdi>'+esc(room.name)+'</bdi>':''
}
function robotError(){
  if(!state.errorCode||stale)return ''
  // V1 values from RoborockErrorCode only. B01 uses a separate numbering scheme.
  const reason=state.hardware?.protocol==='v1'?({
    5:loc('Застряла основная щётка'),6:loc('Застряла боковая щётка'),7:loc('Застряло колесо'),
    8:loc('Робот застрял'),12:loc('Низкий заряд'),23:loc('Не удалось вернуться на базу'),29:loc('Засорён фильтр')
  })[state.errorCode]:''
  return ' '+num(state.errorCode)+(typeof reason==='string'&&reason?' · '+esc(reason):'')
}
function panel() {
  if(editor)return editorPanel()
  const s=state.state
  const channel=!live?loc('Симулятор S8'):stale&&statusError&&!checkProfile?loc('Восстанавливаю связь…'):
    state.local?loc('По Wi-Fi'):state.localPending?loc('Ищу робота по Wi-Fi…'):remote?loc('Через Roborock'):loc('Просмотр через интернет')
  const percent=live?state.progressPercent:Math.round(state.progress*100)
  const progress=s==='cleaning'&&!stale&&Number.isInteger(percent)&&percent>=0&&percent<=100
  const info=stale?(statusError?`${loc('Данные на')} `+fmtTime(lastRead):loc('Обновляю данные…')):
    labels[s]+(progress?' · '+num(percent)+'%':'')
  const actions=controls()
  return `<aside aria-label="${loc('Пульт')}" id="panel" class="surface ${scope==='all'?'':'compact'}">
    <div class="device"><img src="s7.svg" alt="" width="68" height="68"><div><h2>${esc(state.title)}</h2>
    <div class="status ${s==='error'||statusError?'bad':''}"><span>${info}${robotError()}${currentRoom()}</span></div></div>
    <div class="device-tools">${availableOp('locate')?tool('locate','locate',loc('Найти пылесос'),unavailable()):''}
      ${live&&hasFeature('settings')?tool('pane:robot','gear',loc('Настройки робота')):''}</div></div>
    ${progress?`<progress class="clean-progress" aria-label="${loc('Ход уборки')}" value="${percent}" max="100"></progress>`:''}
    <div class="metrics" id="stats">${stats()}</div>
    ${!hasFeature('knownModel')?`<p class="hint">${cloudOnly()?loc('Для этой модели доступен только просмотр состояния.'):loc('Для этой модели доступны основные команды. Карта и дополнительные настройки пока не поддерживаются.')}</p>`:
      cloudOnly()&&!remote?`<p class="hint">${loc('Эта модель принимает команды только через серверы Roborock. Сейчас открыт просмотр.')}</p>`:''}
    ${actions?'<div class="actions">'+actions+'</div>':''}
    ${forecast()}
    ${checkProfile?btn('checkProfile',loc('Проверить настройки'),'refresh','soft'):
      statusError?`<p class="error">${esc(statusError)}</p>`:''}
    ${!stale&&state.waterShortage===true?`<p class="warning" role="status">${icon('water')}${loc('Роботу не хватает воды. Проверьте бак.')}</p>`:''}
    ${destinations()}
    ${settingsRows()}
    <div class="connection"><span>${icon(!live?'robot':state.local||state.localPending?'wifi':'cloud',17)}${channel}${live&&lastRead&&!state.localPending?' · '+fmtTime(lastRead):''}</span>
    ${live?tool('status','refresh',loc('Обновить состояние')):btn('reset',loc('Сбросить демо'),'','textbtn')}</div>
    ${remote?`<small>${loc('Разрешено управление через интернет')}</small>`:''}
  </aside>`
}
function stats(){
  return metric(loc('Заряд'),num(state.battery),'%','battery')+
    (Number.isFinite(state.area)?metric(loc('Убрано'),num(state.area),loc('м²'),'area'):'')+
    (Number.isFinite(state.seconds)?metric(loc('Время'),num(Math.floor(state.seconds/60),0),loc('мин'),'time'):'')
}
function updatePanel(){
  const old=$('#panel')
  if(!old)return
  const {scrollTop}=old, active=old.contains(document.activeElement)?document.activeElement.dataset.act:null
  old.outerHTML=panel()
  $('#panel').scrollTop=scrollTop
  if(active)Array.from($('#panel').querySelectorAll('button')).find(el=>el.dataset.act===active)?.focus({preventScroll:true})
}
function welcome(){
  const help=btn('connect',loc('О подключении'),'info','textbtn')
  const open=btn('openDemo',loc('Открыть демо'),'play',bridge?'textbtn':'primary')
  const body=loginPending?`<p role="status">${loc('Подтвердите вход в окне macOS.')}</p>`:
    openingRobot?`<p role="status">${loc('Подключаюсь к «')}${esc(openingRobot)}${language==='ru'?'»':'”'}…</p>
      ${btn('endSession',loc('Отменить'),'exit','soft')}`:
    choosing?`<p>${loc('Выберите робота в аккаунте Roborock.')}</p>
      <div class="welcome-actions">${btn('connect',loc('Выбрать робота'),'robot','primary')}
      ${btn('endSession',loc('Завершить сеанс'),'exit','soft')}</div>
      ${btn('forgetLogin',loc('Забыть сохранённый вход'),'lock','textbtn')}`:
    bridge?`<p>${loc('Пульт для роботов-пылесосов Roborock')}</p>
      ${signInError?`<p class="error" role="alert">${esc(signInError)}</p>`:''}
      <div class="welcome-actions">
        <strong>${loc('Войти через Mac')}</strong>
        <small id="keychain-help">${loc('Если вход сохранён, подтвердите его с помощью Touch ID или пароля Mac.')}</small>
        ${btn('restoreHome',loc('Войти и управлять дома'),'home','primary',false,'aria-describedby="keychain-help"')}
        ${btn('restore',loc('Только просмотр'),'lock','soft',false,'aria-describedby="keychain-help"')}
        ${btn('login',loc('Войти через Roborock'),'mail','textbtn')}
      </div>
      <div class="welcome-links">${help}${open}</div>`:
    `<p>${loc('Откройте «OpenVacMap» на Mac, чтобы подключить Roborock. В браузере доступно демо.')}</p>${open}${help}`
  return `<section class="welcome-card surface">
    <div class="app-icon"><img src="s7.svg" alt="" width="68" height="68"></div>
    <h1>${choosing?loc('Вы вошли'):loc('OpenVacMap')}</h1>
    ${body}${!loginPending&&!choosing?languageSelector():''}<span id="work" role="status" hidden>${loc('Запрос…')}</span>
  </section>`
}
function draw(){
  syncViewportSoon()
  $('#head').hidden=!live&&!demo
  if(!live&&!demo){
    $('#head').replaceChildren()
    main.className='welcome'
    main.innerHTML=welcome()
    main.scrollTop=0
    return
  }
  const scroll=$('#panel')?.scrollTop||0
  const runs=tab==='history'?$('.run-items'):null
  const runScroll=runs?.scrollTop
  const runsFocused=runs===document.activeElement
  const active=document.activeElement?.dataset.act
  header()
  main.className=tab==='map'?'workspace'+(focusMap?' expanded':''):'detail'
  if(tab==='map'&&panelOnly()){
    main.className='workspace standalone'
    main.innerHTML=`<h1>${loc('Пульт')}</h1>`+panel()
  }else if(tab==='map')main.innerHTML=renderMap()+(focusMap?'':panel())
  else main.innerHTML=details()
  trackDisplayedRoute()
  sizePins()
  centerRobot()
  if($('#panel'))$('#panel').scrollTop=scroll
  if(runs){
    const next=$('.run-items')
    if(next && next.dataset.period===runs.dataset.period){
      next.scrollTop=runScroll
      if(runsFocused&&!modal.open)next.focus({preventScroll:true})
    }
  }
  if(active && !modal.open) Array.from(document.querySelectorAll('button[data-act]')).find(el=>el.dataset.act===active)?.focus({preventScroll:true})
}

function details(){
  const data=tab==='history'?(live?history:demo.runs):tab==='care'?(live?care:demo.care):true
  const titles={history:loc('История уборок'),care:loc('Уход за роботом'),shield:loc('Доступ к роботу')}
  return `<div class="detailtop"><h1>${titles[tab]}</h1>
   ${tab!=='shield'&&live?detailActions():''}</div>
   ${!data?`<section class="surface empty"><h2>${busy?loc('Получаю данные…'):loc('Нет данных')}</h2><p>${esc(failure||loc('Запросите свежие данные у робота.'))}</p></section>`:tab==='history'?historyPage(data):tab==='care'?carePage(data):securityPage()}`
}
function dialog(title,body){
  modal.innerHTML=`<div class="section-title"><h2 tabindex="-1" id="modal-title">${title}</h2>${tool('cancel','close',loc('Закрыть'))}</div>${body}`
  if(!modal.open)modal.showModal()
  modal.scrollTop=0
  $('#modal-title').focus({preventScroll:true})
  syncViewport()
}
async function revokeHome(){
  const token=epoch
  try{
    const result=await bridge.postMessage({op:'disable'})
    if(token===epoch&&result?.ok===true)return true
  }catch{}
  if(token===epoch)await disconnect(loc('Не удалось отменить разрешение. Сеанс закрыт.'))
  return false
}
function cancel(){
  closeJournal()
  clearOptionContext()
  modal.close();modal.replaceChildren()
  if(choosing&&homeIndices.size){
    homeIndices.clear()
    void revokeHome()
  }
  syncViewportSoon()
}
// The backdrop, the padding and the scrollbar all target the dialog.
// Dismiss on click, after the pointer is up, so the map cannot receive it.
function onBackdrop(event){
  if(event.target!==modal||event.button!==0)return false
  const {left,right,top,bottom}=modal.getBoundingClientRect()
  return event.clientX<left||event.clientX>=right||event.clientY<top||event.clientY>=bottom
}
let backdropPress=null
modal.addEventListener('pointerdown',event=>{
  backdropPress=event.isPrimary&&onBackdrop(event)?$('#modal-title'):null
})
modal.addEventListener('pointercancel',()=>{backdropPress=null})
modal.addEventListener('click',event=>{
  const startedOutside=backdropPress?.isConnected
  backdropPress=null
  if(!startedOutside||!onBackdrop(event))return
  event.stopPropagation()
  cancel()
})
modal.addEventListener('cancel',e=>{e.preventDefault();cancel()})
modal.addEventListener('close',trackDisplayedRoute)
document.addEventListener('visibilitychange',trackDisplayedRoute)
function config(key) {
  const values=key==='fan'?fans:water, levels=modes(key)
  const rows=levels.map(n=>{
    const selected=state[key]===n
    const bars=levels.filter(code=>code!==200).map((code,j)=>`<i class="${code<=n?'lit':''}" style="height:${6+j*3}px"></i>`).join('')
    return btn(key+':'+n,`<span class="level" aria-hidden="true">${bars}</span><span>${values[n]}</span>${selected?icon('check',21):''}`,
      '','row mode',false,`aria-pressed="${selected}"`)
  }).join('')
  dialog(key==='fan'?loc('Мощность всасывания'):loc('Влажная уборка'),`<div class="levels">${rows}</div>`+
    (key==='water'&&!levels.includes(200)?`<p>${loc('Чтобы выключить влажную уборку, сначала выберите мощность всасывания и обычный режим мойки.')}</p>`:''))
}
function layers(){
  if(state.direct)return
  const toggle=(act,name,key)=>btn(act,`<span>${name}</span><span class="switch" aria-hidden="true"></span>`,'','row',false,`aria-pressed="${key}"`)
  dialog(loc('Карта'),((!live||frame?.scene)?toggle('path',loc('Маршрут'),showPath)+toggle('labels',loc('Названия комнат'),showLabels):'')+
    (live&&frame?.scene?toggle('hideFinished',loc('Скрывать сразу после уборки'),hideFinished)+
      (canClearRoute(true)&&!routeViewedBefore()?btn('clearStoredRoute',loc('Убрать последний маршрут'),'path','row'):''):
      live&&frame?`<p>${loc('Маршрут уже нарисован на снимке Roborock. Убрать его можно только на интерактивной карте.')}</p>`:'')+
    (frame?.scene?.carpet?toggle('carpet',loc('Ковры от Roborock'),showCarpet):'')+
    (currentLayout()?toggle('decor',loc('Моя обстановка'),showDecor):'')+
    (canDecorate()?btn('decorate',loc('Изменить обстановку'),'sofa','row'):'')+
    (live&&hasFeature('settings')?btn('pane:maps',loc('Карты и этажи'),'map','row'):'' )+
    (live?toggle('autoMap',loc('Обновлять карту в движении'),autoMap)+`<p>${loc('Пока робот убирает или едет на базу, карта обновляется через Roborock примерно раз в 15 секунд. Пока выделена зона, карта не обновляется автоматически.')}</p>`:'')+
    `<p>${loc('Сведите или разведите два пальца, чтобы изменить масштаб, и поверните их, чтобы повернуть карту. Двойной щелчок вернёт исходный вид.')}</p>`)
}
async function loadDetails(){
  if(!live||busy||!['care','history'].includes(tab))return
  if(tab==='history')return requestJournal()
  const token=epoch
  failure=''
  const reading=call('maintenance')
  draw()
  const result=await reading
  if(token!==epoch||!live)return
  if(result)care=result
  draw()
}
function chooseRoom(id){
  if(!hasFeature('roomCleaning')||!state.rooms.some(r=>r.id===id) || (busy && busy!=='status'))return
  if(scope!=='rooms')resetChoice('rooms')
  revision++
  if(chosen.includes(id))chosen=chosen.filter(k=>k!==id)
  else chosen.push(id)
  if(focusMap) say(chosen.length?roomsCount(chosen.length):loc('Выбор снят'))
  draw()
}
async function handle(act){
  const [op,key]=act.split(':')
  const n=Number(key)
  if(op==='cancel')return cancel()
  if(op==='alerts')return toggleAlerts()
  if((live||demo)&&['estimate','older','report','saveReport','heat','past','pastLayer','month','jourDay'].includes(op)){
    if(statusFlight){
      const current=$('#modal-title')
      await statusFlight
      if(current!==$('#modal-title'))return
    }
    if(live||demo)return journalAction(op,key)
    return
  }
  if(live&&hasFeature('settings')&&!editor&&['pane','pref','cmd','sendCmd','pickTimer','pickScene','pickFloor','pickMode'].includes(op))return commandAction(op,key)
  if(op==='disconnect'||op==='endSession')return disconnect()
  if(op==='disable'||op==='relock'||op==='homeOnly') {
    if(!live||!writable)return
    const narrow=op==='homeOnly'
    if(narrow&&!remote)return
    const token=epoch
    writable=narrow;remote=false;revision++
    draw()
    try {
      const result=await bridge.postMessage({op:narrow?'homeOnly':'disable'})
      if(token!==epoch)return
      if(result?.ok) return say(narrow?loc('Команды через интернет выключены.'):loc('На Mac оставлен только просмотр. Уборка продолжится.'))
    } catch {}
    if(token===epoch) return disconnect(loc('Не удалось подтвердить блокировку. Сеанс закрыт.'))
    return
  }
  if((live||demo)&&hasFeature('presets')&&!editor&&tab==='map'){
    if(op==='profiles')return showProfiles()
    if(op==='newPreset'||op==='editProfile')return editProfile(n)
    if(op==='removePreset')return removeProfile(n,false)
  }
  if((statusFlight||mapFlight)&&['saveProfile','deleteProfile','applyProfile','hideFinished','resetPart','capabilities'].includes(op)){
    const token=epoch,choice=revision,origin=tab,trigger=document.querySelector('[data-act="'+act+'"]')
    if(waiting)return
    waiting=true
    await (statusFlight||mapFlight)
    if(token!==epoch)return
    waiting=false
    if(busy||origin!==tab||choice!==revision||!trigger?.isConnected&&!['resetPart','capabilities'].includes(op))
      return say(loc('Данные обновились. Проверьте выбор.'),true)
  }
  if(mapFlight&&['pause','stop','fan','water'].includes(op)){
    const token=epoch, previous=state.state, choice=revision
    const urgent=['pause','stop'].includes(op)
    if(waiting)return
    waiting=true
    if(urgent)say(loc('Карта загружается. Чтобы сразу остановить робота, нажмите кнопку на корпусе.'),true)
    await mapFlight
    if(token!==epoch)return
    waiting=false
    if(state.state!==previous||tab!=='map'||busy||modal.open||choice!==revision){
      if(urgent)say(loc('Команда не отправлена. Проверьте состояние робота.'),true)
      return
    }
    if(urgent)say('')
  }
  if(statusFlight && ['fan','water','start','locate','resume','dock','stop','pause','mapNow','enable','enableRemote'].includes(op)){
    if(waiting)return
    waiting=true
    const token=epoch,choice=revision,previous=state.state,origin=tab
    await statusFlight
    if(token!==epoch)return
    waiting=false
    if(choice!==revision||state.state!==previous||tab!==origin||stale&&!['pause','stop'].includes(op)){
      if(['pause','stop'].includes(op))say(loc('Команда не отправлена. Проверьте состояние робота.'),true)
      return
    }
  }
  const editSelection=busy==='status'&&['room','passes','scope','clearZone','zones','edit','decorate'].includes(op)
  if(busy && !editSelection && !['tab','view','focus','center','rotate','minus','plus'].includes(op)){
    say(loc('Дождитесь ответа. Если нужно срочно остановить пылесос, нажмите кнопку на корпусе.'),true);return
  }
  if(!live&&!demo&&!['openDemo','connect','login','restore','restoreHome','devices','forgetLogin','select','selectLocal'].includes(op))return
  switch(op) {
    case 'decorate':return startEditor()
    case 'edit':return editTool(key)
    case 'carpet':showCarpet=!showCarpet;layers();break
    case 'decor':showDecor=!showDecor;layers();break
    case 'openDemo':if(!demo)openDemo();return
    case 'exitDemo':if(demo)clearPrivate();return
    case 'tab':
      if(!selectableTab(key))return
      if(editor&&tab!==key)return say(loc('Завершите расстановку или нажмите Esc.'))
      if(tab!==key)say('')
      tab=key; focusMap=false;main.scrollTop=0;failure='';draw()
      if(live&&['care','history'].includes(tab)&&(statusFlight||mapFlight)){
        const token=epoch
        await (statusFlight||mapFlight)
        if(token!==epoch||tab!==key)return
      }
      if(live && (tab==='care'&&!care||tab==='history'&&(!history||journalDirty||now()-journalUpdated>840000)))await loadDetails()
      return
    case 'connect':case 'openDevices':return connect()
    case 'login':case 'restore':case 'restoreHome':return signIn(op)
    case 'devices':return refreshDevices()
    case 'forgetLogin':{
      if(demo)return
      if(modal.open)cancel()
      const result=await call(op)
      if(result)say(clean(result.message||loc('Сохранённый вход удалён.')))
      return
    }
    case 'select':case 'selectLocal':return select(n,op==='selectLocal')
    case 'connectionOptions':
      if(modal.open)cancel()
      return handle('tab:shield')
    case 'enable':case 'enableRemote':
      if(stale||cloudOnly()&&(op==='enable'||!hasFeature('knownModel')))return
      if(await unlock(op==='enableRemote'))say(remote?loc('Теперь можно управлять и вне дома.'):loc('Команды доступны по Wi-Fi.'))
      return
    case 'view':
      if(!['2d','3d'].includes(key)||view===key)return
      view=key;break
    case 'follow':
      if(!frame?.scene?.bot||scope==='zone')return
      if(following)resetZoom()
      else {following=true;zoom=Math.max(2,zoom);pivot=null}
      break
    case 'focus':focusMap=!focusMap;break
    case 'layers':return layers()
    case 'mapNow':case 'refreshZone':return getMap()
    case 'path':showPath=!showPath;layers();break
    case 'clearRoute':case 'clearStoredRoute':
      if(clearRoute()){
        if(modal.open)cancel()
        draw()
        say(loc('Маршрут убран с карты. История сохранена.'))
      }
      return
    case 'hideFinished':{
      if(!live||!frame?.scene)return
      const token=epoch, value=!hideFinished, current=$('#modal-title')
      if(!await call('hideFinished',{value})||token!==epoch)return
      hideFinished=value
      if(current?.isConnected)layers()
      break
    }
    case 'labels':showLabels=!showLabels;layers();break
    case 'autoMap':if(state.direct)return;autoMap=!autoMap;if(autoMap)queueMap();layers();break
    case 'rotate':return moveMap({type:'rotate',delta:90})
    case 'minus':case 'plus':return moveMap({type:'zoom',delta:(op==='plus'?1:-1)*Math.log(1.25)})
    case 'center':resetZoom();break
    case 'checkProfile':case 'status':return status()
    case 'reload':return loadDetails()
    case 'chart':chart=key;break
    case 'scope':
      if(modal.open)cancel()
      if(key===scope||!['all','rooms','zone'].includes(key))return
      if(key==='rooms'&&!hasFeature('roomCleaning')||key==='zone'&&(!live||!hasFeature('map')||state.direct||state.floor===null))return
      resetChoice(key)
      if(key==='zone'){
        view='2d';stopFollowing()
        if(!frame||frame.scene&&!canZone()){draw();return getMap()}
      }
      break
    case 'clearZone':resetZones();revision++;break
    case 'zones':return zoneAction(key)
    case 'room':return chooseRoom(n)
    case 'passes':passes=n;revision++;break
    case 'applyProfile':return applyProfile(n)
    case 'saveProfile':return rememberProfile(n)
    case 'deleteProfile':return removeProfile(n,true)
    case 'resetPart':return resetPart(key)
    case 'capabilities':return showCapabilities()
    case 'fan':case 'water':
      if(!modes(op).length)return
      if(!key)return config(op)
      if(!modes(op).includes(n))return
      cancel()
      if(state[op]===n)return
      return action(op==='fan'?'setFan':'setWater',{value:n})
    case 'goTo':
      if(!live||scope!=='zone'||!canZone()||!zone||fixedZones.length||!['idle','charging'].includes(state.state))return
      return action('goTo',{scope,rooms:[],floor:state.floor,passes:1,zone:zone.slice(),mapId:frame.mapId},
        ()=>canZone()&&!!zone&&!fixedZones.length)
    case 'start':
      if(!readyChoice()||!['idle','charging'].includes(state.state))return
      return action('start',{scope,rooms:chosen.slice(),floor:state.floor,passes,
        ...(scope==='zone'?zoneRequest():{})})
    case 'stop':case 'dock':case 'locate':case 'pause':case 'resume':return action(op)
    case 'reset':if(demo)openDemo();return
  }
  draw()
}
document.addEventListener('click',e=>{
  if(dragged && e.detail){dragged=false;return}
  const button=e.target.closest('button[data-act]')
  if(button&&!button.disabled){void handle(button.dataset.act);return}
  if(!e.target.closest('#art')||modal.open||busy&&busy!=='status')return
  if(editor)return placeObject(e)
  if(scope==='zone')return pickZoneOnMap(e)
  const room=e.target.closest('[data-room]')
  if(room)return chooseRoom(Number(room.dataset.room))
  if(e.target.closest('[data-unassigned]')){
    dialog(loc('Участок без отдельной комнаты'),
      `<p>${loc('На карте Roborock этот участок не выделен как отдельная комната. Обведите его прямоугольником.')}</p>`+
      (canZone()?btn('scope:zone',loc('Выделить зону'),'area','primary'):btn('cancel',loc('Понятно'),'','soft')))
  }
})
// macOS menu items cannot start cleaning or change robot settings.
window.openvacmapMenu=key=>{
  if(!(live||demo)||modal.open||drag||editor||busy&&!['status','map'].includes(busy))return
  const section={'1':'map','2':'history','3':'care','4':'shield'}[key]
  if(section)return void handle('tab:'+section)
  if(key==='r'&&live&&!busy){
    if(tab==='map')void status()
    if(tab==='history'||tab==='care')void loadDetails()
    return
  }
  if(key==='k'&&hasFeature('presets')){
    if(tab!=='map'||focusMap)void handle('tab:map')
    return void handle('profiles')
  }
  if(tab!=='map'||live&&!frame)return
  const op={'+':'plus','-':'minus','0':'center'}[key]
  if(op)void handle(op)
}
document.addEventListener('keydown',e=>{
  if(modal.open&&['ArrowUp','ArrowDown'].includes(e.key)&&!e.target.closest('select')){
    const buttons=[...modal.querySelectorAll('.levels button:enabled,.profiles button.profile:enabled')]
    if(!buttons.length)return
    e.preventDefault()
    const i=buttons.indexOf(document.activeElement)
    const down=e.key==='ArrowDown'
    buttons[i<0?(down?0:buttons.length-1):(i+(down?1:-1)+buttons.length)%buttons.length].focus()
    return
  }
  if(e.key==='Escape' && !modal.open){
    if(openingRobot){void disconnect(loc('Подключение отменено.'));return}
    if(drag){abortDrag();draw()}
    else if(editor)endEditor(false)
    else if(focusMap)handle('focus')
    else if(!zone&&fixedZones.length)handle('zones:'+(fixedZones.length-1))
    else if(zone)handle('clearZone')
  }
})
setInterval(()=>{
  if(document.hidden||modal.open||busy||drag||(!live&&!demo))return
  if(live) {
    if(!checkProfile&&now()>=nextRead)return void status()
    if(mapDue())void getMap(true)
  } else {
    const old=state.state
    state=demo.update()
    if(tab!=='map')return
    if(old!==state.state)draw()
    else if(state.state==='cleaning') {
      if(!window.matchMedia('(prefers-reduced-motion: reduce)').matches)$('#art').innerHTML=mapArt()
      if($('#stats'))$('#stats').innerHTML=stats()
      const eta=$('.forecast')
      if(eta)eta.outerHTML=forecast()
      const progress=$('.clean-progress')
      if(progress){
        progress.value=Math.round(state.progress*100)
        $('#panel .status').textContent=labels[state.state]+' · '+progress.value+'%'
      }
    }
  }
},2000)
draw()
void setLanguage()
