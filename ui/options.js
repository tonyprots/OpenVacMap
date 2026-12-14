'use strict'
// Read the firmware's available modes only when settings open.
// Link reads to changes explicitly here. The SDK catalog is not a menu.
let classicModes=false, mopRoutes=[], availableModes=[], featureAttempt=0
let optionContext=null
function clearOptionContext(){optionContext=null}
function resetCommands(){
  clearOptionContext()
  classicModes=false;availableModes=[];mopRoutes=[];capabilities=null;featureAttempt=0;lastOptionRead=0
}
function rememberFeatures(answer){
  if(!Array.isArray(answer?.features))return
  capabilities=new Set(answer.features.filter(k=>typeof k==='string'))
  availableModes=(Array.isArray(answer.modes)?answer.modes:modelCatalog[state.model]?.modes||[]).filter(n=>[1,2,3,4].includes(n))
  classicModes=answer.classicModes===true&&availableModes.length>0&&modes('water').length>0
  mopRoutes=Array.isArray(answer.mopRoutes)?answer.mopRoutes.filter(n=>[300,301,303,304].includes(n)):[]
}
const supports=key=>capabilities?.has(key)===true
const roomsReady=()=>hasFeature('roomCleaning')&&Number.isInteger(state.floor)&&!state.roomsStale&&state.rooms.length>0
const presentDock=()=>['collect','wash','dry'].some(key=>state.hardware?.[key]===true)
const routeNames=localizedTable(()=>({300:loc('Обычный'),301:loc('Тщательный'),303:loc('Особо тщательный'),304:loc('Быстрый'),305:loc('Особо тщательный')}))
function cleaningMode(){
  if(!modes('water').length)return 'dry'
  if(state.fan===106||state.water===204)return '4'
  if(state.profileBlock==='auto')return 'auto'
  if(!state.fan||!water[state.water])return ''
  return state.water===200?'1':state.fan===105?'3':'2'
}
function cleaningLabel(){
  const mode=cleaningMode()
  if(mode==='dry')return loc('Сухая уборка')
  if(mode==='auto')return loc('Авто')
  return mode?loc(commandCatalog.SET_CLEAN_MOTOR_MODE.fields.mode[1][mode]):loc('Настроить')
}
function detailActions(){
  const target=!hasFeature('settings')?'':tab==='history'?btn('pane:timers',loc('Расписание'),'calendar','soft'):
    (presentDock()?btn('pane:base',loc('Станция'),'dock','soft'):'')+btn('pane:robot',loc('Настройки робота'),'gear','soft')
  return '<div class="detail-tools">'+target+tool('reload','refresh',loc('Обновить'),!!busy,'soft')+'</div>'
}
function optionRow(op,label,symbol,value=''){
  return btn(op,'<span>'+esc(label)+'</span>'+(value?'<small>'+esc(value)+'</small>':'')+icon('next',16),symbol,'option-row')
}
const paneTitles=localizedTable(()=>({clean:loc('Режим уборки'),rooms:loc('Уборка по комнатам'),maps:loc('Карты и этажи'),robot:loc('Настройки робота'),
  base:loc('Станция'),timers:loc('Расписание'),scenes:loc('Сценарии Roborock'),drive:loc('Ручное управление'),floors:loc('Сменить этаж')}))
const preferences=localizedTable(()=>({
  volume:[loc('Громкость'),'sound','GET_SOUND_VOLUME','CHANGE_SOUND_VOLUME'],
  quiet:[loc('Тихие часы'),'moon','GET_DND_TIMER','SET_DND_TIMER'],
  charge:[loc('Зарядка по времени'),'battery','GET_VALLEY_ELECTRICITY_TIMER','SET_VALLEY_ELECTRICITY_TIMER','is_supported_valley_electricity'],
  lock:[loc('Блокировка кнопок'),'lock','GET_CHILD_LOCK_STATUS','SET_CHILD_LOCK_STATUS','is_set_child_supported'],
  light:[loc('Подсветка кнопок'),'robot','GET_LED_STATUS','SET_LED_STATUS','is_led_status_switch_supported'],
  avoidance:[loc('Объезд препятствий'),'path','GET_COLLISION_AVOID_STATUS','SET_COLLISION_AVOID_STATUS','is_avoid_collision_supported'],
  firmware:[loc('Обновление прошивки'),'refresh','get_firmware_info','set_silent_ota'],
  zone:[loc('Часовой пояс'),'time','GET_TIMEZONE','SET_TIMEZONE'],
  schedules:[loc('Расписание в облаке'),'cloud','get_schedules'],
  carpets:[loc('Ковры при влажной уборке'),'rug','GET_CARPET_CLEAN_MODE','SET_CARPET_CLEAN_MODE','is_carpet_supported'],
  boost:[loc('Усиление на ковре'),'fan','GET_CARPET_MODE','SET_CARPET_MODE','is_carpet_supported'],
  deep:[loc('Глубокая чистка ковров'),'rug','APP_GET_CARPET_DEEP_CLEAN_STATUS','APP_SET_CARPET_DEEP_CLEAN_STATUS','is_carpet_deep_clean_supported'],
  order:[loc('Порядок комнат'),'path','GET_CLEAN_SEQUENCE','SET_CLEAN_SEQUENCE','is_order_segment_clean_supported'],
  custom:[loc('Мощность и мытьё по комнатам'),'tune','GET_CUSTOMIZE_CLEAN_MODE','SET_CUSTOMIZE_CLEAN_MODE'],
  grain:[loc('Уборка вдоль покрытия'),'path','GET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS','SET_CLEAN_FOLLOW_GROUND_MATERIAL_STATUS','is_support_floor_direction'],
  detectFloor:[loc('Распознавание покрытия'),'layers','GET_IDENTIFY_GROUND_MATERIAL_STATUS','SET_IDENTIFY_GROUND_MATERIAL_STATUS','is_support_floor_edit'],
  detectFurniture:[loc('Распознавание мебели'),'sofa','GET_IDENTIFY_FURNITURE_STATUS','SET_IDENTIFY_FURNITURE_STATUS','is_support_furniture'],
  bin:[loc('Автовыгрузка пыли'),'dock','GET_DUST_COLLECTION_SWITCH_STATUS','SET_DUST_COLLECTION_SWITCH_STATUS'],
  suction:[loc('Мощность выгрузки'),'fan','GET_DUST_COLLECTION_MODE','SET_DUST_COLLECTION_MODE','is_dust_collection_setting_supported'],
  wash:[loc('Мойка салфетки'),'water','GET_WASH_TOWEL_MODE','SET_WASH_TOWEL_MODE'],
  washTime:[loc('Частота мойки'),'time','GET_SMART_WASH_PARAMS','SET_SMART_WASH_PARAMS'],
  dry:[loc('Автосушка'),'fan','APP_GET_DRYER_SETTING','APP_SET_DRYER_SETTING']
}))
const listSources={timers:'GET_TIMER',scenes:'get_scenes',floors:'GET_MULTI_MAPS_LIST'}
function validSettings(){
  const spec=(name,write)=>commandCatalog[name]?.write===write
  return Object.values(preferences).every(([, ,read,write])=>spec(read,false)&&(!write||spec(write,true)))&&
    Object.values(listSources).every(name=>spec(name,false))
}
function prefLink(key){
  const [label,symbol,reader,,feature]=preferences[key]
  if(commandCatalog[reader].cloud&&state.direct)return ''
  if(key==='carpets'&&!state.hardware?.carpetLift)return ''
  if((key==='carpets'||key==='grain')&&!modes('water').length)return ''
  if(feature&&!supports(feature)&&!(key==='avoidance'&&supports('is_two_gears_no_collision_supported')))return ''
  return optionRow('pref:'+key,label,symbol)
}
const optionBlock=(title,body)=>body?'<section class="opt-block">'+(title?'<h3>'+title+'</h3>':'')+'<div>'+body+'</div></section>':''
const settingLink=(name,label,symbol,value)=>optionRow('cmd:'+name,label,symbol,value)
const menuLink=(key,label,symbol,value)=>optionRow('pane:'+key,label||paneTitles[key],symbol,value)
const optionBody=html=>'<div class="opt-body">'+html+'</div>'
function roomOptions(){
  if(!roomsReady())return ''
  return (classicModes?prefLink('custom'):'')+(state.rooms.length>1?prefLink('order'):'')+
    (supports('is_support_floor_edit')?settingLink('SET_SEGMENT_GROUND_MATERIAL',loc('Покрытие пола'),'layers'):'')+
    (state.hardware?.roomNames&&supports('is_room_name_supported')?settingLink('NAME_SEGMENT',loc('Название комнаты'),'edit'):'')
}
function modePicker(){
  const choices=commandCatalog.SET_CLEAN_MOTOR_MODE.fields.mode[1]
  const icons={1:'fan',2:'robot',3:'water',4:'map'}
  const buttons=Object.entries(choices).filter(([id])=>availableModes.includes(Number(id))&&(id!=='4'||roomsReady())).map(([id,label])=>
    btn('pickMode:'+id,esc(loc(label)),icons[id],'mode-choice',false,'aria-pressed="'+(id===cleaningMode())+'"')).join('')
  return `<div class="mode-picker" role="group" aria-label="${loc('Способ уборки')}">`+buttons+'</div>'+
    '<div class="cmd-form mode-submit" data-name="SET_CLEAN_MOTOR_MODE" hidden>'+
    '<input type="hidden" name="mode"><p class="hint"></p><p class="error" role="alert" hidden></p>'+
    btn('sendCmd:SET_CLEAN_MOTOR_MODE',loc('Применить режим'),'','primary')+'</div>'
}
function selectMode(id){
  const form=$('.mode-submit')
  if(!form||!classicModes||!availableModes.includes(Number(id)))return
  form.hidden=String(id)===cleaningMode()
  form.querySelector('input').value=id
  form.querySelector('.hint').textContent=id==='4'?loc('В каждой комнате робот применит её настройки.'):
    loc('Для включённых функций робот выберет обычную мощность, среднюю подачу воды и стандартный маршрут.')
  form.querySelector('[role=alert]').hidden=true
  for(const button of modal.querySelectorAll('.mode-choice'))button.setAttribute('aria-pressed',String(button.dataset.act==='pickMode:'+id))
}
function paneContent(key){
  const hw=state.hardware||{}, ready=['idle','charging'].includes(state.state)
  const linked=!state.direct, floor=Number.isInteger(state.floor)
  if(key==='clean'){
    const canMop=classicModes&&state.water>=201&&state.water<=203&&state.fan!==106&&mopRoutes.length>1
    const mode=classicModes&&ready?modePicker():''
    const parts=[]
    if(!stale&&typeof state.tankAttached==='boolean')parts.push(state.tankAttached?loc('Бак установлен'):loc('Бак снят'))
    if(!stale&&typeof state.mopAttached==='boolean')parts.push(state.mopAttached?loc('Держатель салфетки установлен'):loc('Держатель салфетки снят'))
    const accessories=parts.length?'<p class="accessories">'+parts.map(esc).join(' · ')+'</p>':''
    return mode+accessories+optionBlock('',(!mode&&modes('fan').length?optionRow('fan',loc('Мощность'),'fan',fans[state.fan]):'')+
      (!mode&&modes('water').length?optionRow('water',loc('Влажная уборка'),'water',water[state.water]):'')+
      (canMop?settingLink('SET_MOP_MODE',loc('Маршрут мытья'),'path',routeNames[hw.mopRoute]):'')+
      (supports('is_clean_count_setting_supported')&&scope==='all'?settingLink('SET_CLEAN_REPEAT_TIMES',loc('Проходы по всей квартире'),'refresh'):'')+
      (roomOptions()?menuLink('rooms',loc('Настройки комнат'),'tune'):'')+prefLink('grain'))+
      optionBlock(loc('Ковры'),prefLink('boost')+prefLink('carpets')+prefLink('deep'))+
      optionBlock('',(state.state==='idle'?settingLink('APP_SPOT',loc('Убрать вокруг робота'),'locate'):'')+
      (state.local&&state.state==='idle'&&supports('is_remote_supported')?settingLink('APP_RC_START',loc('Ручное управление'),'robot'):''))
  }
  if(key==='robot'){
    return optionBlock('',prefLink('volume')+prefLink('quiet')+prefLink('charge')+prefLink('lock')+prefLink('light')+prefLink('avoidance'))+
      optionBlock('',(presentDock()?menuLink('base','','dock'):'')+prefLink('firmware'))
  }
  if(key==='rooms')return optionBlock('',roomOptions())
  if(key==='maps'&&linked)return optionBlock('',
    (supports('is_multi_floor_supported')?menuLink('floors','','layers'):'')+
    (floor&&supports('is_multi_floor_supported')?settingLink('NAME_MULTI_MAP',loc('Название этажа'),'edit'):'')+
    (floor&&supports('is_support_backup_map')?settingLink('MANUAL_BAK_MAP',loc('Резервная копия карты'),'map'):'')+
    (!floor&&hw.docked&&supports('is_support_quick_map_builder')?settingLink('APP_START_BUILD_MAP',loc('Построить первую карту'),'map'):'')+
    (roomOptions()?menuLink('rooms',loc('Комнаты и покрытия'),'tune'):'')+prefLink('detectFloor')+prefLink('detectFurniture'))
  if(key==='drive'&&state.local&&state.state==='manual')return optionBlock('',
    settingLink('APP_RC_MOVE',loc('Короткий манёвр'),'path')+settingLink('APP_RC_STOP',loc('Остановить манёвр'),'stop')+
    settingLink('APP_RC_END',loc('Завершить ручное управление'),'exit'))
  if(key==='base'&&presentDock()){
    const onBase=ready&&hw.docked&&!hw.collecting&&!hw.washing&&!hw.drying
    return optionBlock(loc('Пыль'),hw.collect?(hw.collecting?settingLink('APP_STOP_COLLECT_DUST',loc('Остановить выгрузку'),'stop'):
      onBase?settingLink('APP_START_COLLECT_DUST',loc('Выгрузить пыль'),'dock'):'')+prefLink('bin')+prefLink('suction'):'')+
      optionBlock(loc('Салфетка'),(hw.wash?(hw.washing?settingLink('APP_STOP_WASH',loc('Остановить мойку'),'stop'):
      onBase?settingLink('APP_START_WASH',loc('Вымыть салфетку'),'water'):'')+prefLink('wash')+prefLink('washTime'):'')+
      (hw.dry?prefLink('dry')+(hw.drying||onBase?settingLink('APP_SET_DRYER_STATUS',hw.drying?loc('Остановить сушку'):loc('Высушить салфетку'),'fan'):''):''))
  }
  return ''
}

function optionBack(parent){
  if(!parent||!Object.hasOwn(paneTitles,parent))return ''
  return btn('pane:'+parent,esc(paneTitles[parent]),'back','opt-back textbtn')
}
function progressDialog(title){
  const token=epoch,origin=tab,selection=revision
  dialog(title,`<p class="opt-progress" role="status">${loc('Получаю данные…')}</p>`)
  const marker=$('.opt-progress')
  return ()=>token===epoch&&live&&modal.open&&marker.isConnected&&origin===tab&&selection===revision
}
async function openPane(key){
  if(!Object.hasOwn(paneTitles,key)||!live||!hasFeature('settings'))return
  const title=paneTitles[key], source=listSources[key]
  const parent=key==='base'&&optionContext?.pane==='robot'?'robot':
    key==='rooms'&&['maps','clean'].includes(optionContext?.pane)?optionContext.pane:null
  optionContext={pane:key}
  if(source){
    const waiting=progressDialog(title)
    const result=await readSetting(source)
    if(!waiting())return
    if(!result?.ok)return showReadError(title,result,'pane:'+key,key==='timers'?prefLink('schedules'):'')
    const rows=result.details||{}
    optionContext={pane:key,choices:rows}
    return dialog(title,optionBody(listOptions(key,rows)))
  }
  if(!capabilities&&!moving()&&!stale&&now()-featureAttempt>=15000){
    const waiting=progressDialog(title)
    featureAttempt=now()
    const token=epoch,answer=await call('capabilities')
    if(token===epoch&&live)rememberFeatures(answer)
    if(!waiting())return
  }
  const content=paneContent(key)
  const hint=content?'':moving()?loc('Настройки будут доступны после остановки робота.'):
    capabilities?loc('Робот не указал, какие настройки доступны для этой карты.'):loc('Не удалось проверить возможности робота. Попробуйте позже.')
  dialog(title,optionBody(optionBack(parent)+(content||'<p>'+hint+'</p>')))
}
function listOptions(key,rows){
  if(key==='floors'){
    const maps=Object.entries(rows).filter(([id])=>/^Карта №\d+$/.test(id))
    return optionBlock('',maps.map(([label,title])=>{
      const id=Number(label.split('№')[1])
      return id===state.floor?'<div class="current-map">'+icon('check')+esc(title)+`<small>${loc('Текущий этаж')}</small></div>`:
        optionRow('pickFloor:'+id,title,'map',deviceText(label))
    }).join(''))||`<p>${loc('Сохранённых карт пока нет.')}</p>`
  }
  const timers=key==='timers'
  const entries=Object.entries(rows).filter(([id])=>/^[1-9]\d{0,9}$/.test(id))
    .sort((a,b)=>parseInt(a[1])-parseInt(b[1]))
  const items=entries.map(([id,text])=>{
    const value=String(text).replace(/^\d+\. /,'')
    if(!timers)return optionRow('pickScene:'+id,value,'play')
    const match=value.match(/^(\d\d:\d\d) · (.+?)(?: · (вкл\.|выкл\.))?$/)
    return btn('pickTimer:'+id,'<span><strong>'+esc(deviceText(match?.[1]||value))+'</strong>'+
      (match?'<small>'+esc(deviceText(match[2]))+'</small>':'')+'</span>'+
      (match?.[3]?'<small>'+(match[3]==='вкл.'?loc('Включено'):loc('Выключено'))+'</small>':'')+icon('next',16),'','option-row timer-row')
  }).join('')
  const empty=timers?loc('На роботе пока нет расписания.'):loc('Создайте сценарий в приложении Roborock на телефоне. Он появится здесь.')
  if(!timers)return items?optionBlock('',items):'<p>'+empty+'</p>'
  return (items?optionBlock('',items):'<p>'+empty+'</p>')+
    (modes('fan').includes(102)&&modes('water').includes(202)&&
      (mopRoutes.length?mopRoutes:modelCatalog[state.model]?.routes||[]).includes(300)?
      btn('cmd:SET_TIMER',loc('Добавить уборку'),'plus','soft opt-add'):'')+
    optionBlock('',prefLink('zone')+prefLink('schedules'))
}
function pickedItem(op,id){
  const context=optionContext
  if(!context?.choices||!modal.open||!/^\d+$/.test(id))return
  if(op==='pickFloor'){
    if(context.pane!=='floors'||id===String(state.floor))return
    const name=context.choices['Карта №'+id]
    if(name)return commandDialog('LOAD_MULTI_MAP',{map:id},name)
    return
  }
  if(!Object.hasOwn(context.choices,id))return
  const text=String(context.choices[id]).replace(/^\d+\. /,'')
  if(op==='pickScene'&&context.pane==='scenes')return commandDialog('execute_scene',{choice:id},text)
  if(op!=='pickTimer'||context.pane!=='timers')return
  context.choice=id
  dialog(loc('Уборка по расписанию'),optionBody(optionBack('timers')+'<p class="time-label">'+esc(deviceText(text))+'</p>'+
    optionBlock('',settingLink('UPD_TIMER',loc('Включить или выключить'),'calendar')+
      settingLink('DEL_TIMER',loc('Удалить расписание'),'trash'))))
}
