'use strict'
const serviceParts=localizedTable(()=>({
  brush:[loc('Основная щётка'),300,loc('Уберите волосы с торцов валика.')],
  side:[loc('Боковая щётка'),200,loc('Осмотрите щетинки и ось.')],
  filter:[loc('Фильтр'),150,loc('Полностью просушите промытый фильтр.')],
  sensor:[loc('Датчики'),30,loc('Протрите мягкой сухой тканью.')]
}))
function careIssue(){
  if(!live)return loc('В деморежиме сброс недоступен.')
  if(stale)return loc('Жду ответа робота. Сброс пока недоступен.')
  if(!['idle','charging'].includes(state.state)||['busy','error','unconfirmed'].includes(state.profileBlock))
    return loc('Сброс доступен, когда уборка завершена и робот в ожидании или на зарядке.')
  if(!state.local&&!remote)return loc('Для сброса подключите Mac и робота к одной сети Wi-Fi.')+
    (state.direct?'':` ${loc('Управление вне дома можно включить в разделе «Доступ».')}`)
  return ''
}
function carePage(data){
  const readOnly=cloudOnly()
  const issue=readOnly?'':careIssue()
  const rows=Object.entries(serviceParts).map(([key,[title,hours,desc]])=>{
    const value=data[key], valid=Number.isFinite(value)&&value>=0&&value<=hours
    const ratio=valid?value/hours:0, available=Array.isArray(data.resettable)&&data.resettable.includes(key)
    if(readOnly&&!valid)return ''
    const tip=readOnly?desc:!valid?loc('Робот не передал данные. Сброс недоступен.'):live&&!available?
      value===hours?loc('Наработка уже на нуле.'):loc('Робот не подтвердил наработку. Сброс недоступен.'):desc
    return '<div class="part"><div class="part-info"><strong>'+title+'</strong><p>'+tip+'</p></div>'+
      '<div class="part-level"><b class="'+(valid&&ratio<.15?'soon':'')+'">'+(valid?num(value)+` ${loc('ч')}`:'—')+'</b>'+
      (valid?'<progress value="'+value+'" max="'+hours+`" aria-label="${loc('Остаток ресурса,')} `+title+'"></progress>':'')+'</div>'+
      (readOnly?'':btn('resetPart:'+key,loc('Сбросить'),'refresh','soft',!!issue||!valid||!available||!!busy&&busy!=='status',
        `aria-label="${loc('Сбросить счётчик «')}`+title+(language==='ru'?'»':'”')+'"'))+'</div>'
  }).join('')
  const stats=(Number.isFinite(data.count)?metric(loc('Уборок'),num(data.count),''):'')+
    (Number.isFinite(data.area)?metric(loc('Площадь'),num(data.area),loc('м²')):'')+
    (Number.isFinite(data.seconds)?metric(loc('Время'),num(data.seconds/3600),loc('ч')):'')
  const help=readOnly?loc('Для этой модели доступен только просмотр счётчиков.'):
    loc('Сбрасывайте счётчики щёток и фильтра после замены, а датчиков — после очистки. Робот начнёт отсчёт заново.')
  return `<div class="surface sheet"><h2>${loc('Осталось до обслуживания')}</h2><p>`+help+'</p>'+
    (issue?'<p class="hint">'+esc(issue)+'</p>':'')+(failure?'<p class="error">'+esc(failure)+'</p>':'')+
    '<div class="parts">'+rows+'</div>'+(stats?`<h2>${loc('За всё время')}</h2><div class="summary">`+stats+'</div>':'')+'</div>'
}
async function resetPart(part){
  if(!live||tab!=='care'||busy||!Object.hasOwn(serviceParts,part)||!Array.isArray(care?.resettable)||
      !care.resettable.includes(part)||!Number.isFinite(care[part])||careIssue())return
  const token=epoch,choice=revision,previous=care
  const valid=()=>live&&token===epoch&&choice===revision&&tab==='care'&&care===previous&&!careIssue()
  if(now()-lastRead>35000)await status()
  if(!valid())return
  if(!writable&&!await unlock())return
  if(!valid()||!writable)return
  const operation=call('resetPart',{part})
  draw()
  const result=await operation
  if(token!==epoch||!live)return
  if(result?.cancelled){draw();return}
  // Read counters again even if the acknowledgment was lost. Never repeat the write.
  care=null
  if(result?.ok)say(loc('Счётчик «')+serviceParts[part][0]+loc('» сброшен. Робот подтвердил нулевую наработку.'))
  if(tab==='care')await loadDetails()
  else draw()
}
// This tab only changes a local macOS preference. Leave the robot command channel
// free and discard late replies from previous sessions.
let alertsPending=-1
function alertsRow(){
  const enabled=state.alerts==='on'
  const text=state.alerts==='denied'
    ?loc('Разрешите «OpenVacMap» показывать уведомления в разделе «Уведомления» системных настроек Mac.')
    :loc('Пока сеанс открыт, «OpenVacMap» сообщит, когда робот вернётся на базу или выдаст ошибку.')
  return '<section class="security-row">'+icon('info',22)+'<div><h2>'+loc('Уведомления на Mac')+'</h2>'+
    '<p role="status" id="alerts-note">'+text+'</p>'+
    btn('alerts',enabled?loc('Выключить уведомления'):loc('Включить уведомления'),'','soft',alertsPending===epoch,
      'aria-describedby="alerts-note"')+'</div></section>'
}
async function toggleAlerts(){
  if(!live||!bridge||tab!=='shield'||modal.open||alertsPending===epoch||navigator.userActivation?.isActive===false)return
  const token=epoch, value=state.alerts!=='on', button=$('button[data-act="alerts"]')
  if(!button||button.disabled)return
  alertsPending=token
  const focused=document.activeElement===button
  button.disabled=true
  let result
  try {result=await bridge.postMessage({op:'alerts',value})} catch {}
  if(token!==epoch||!live)return
  alertsPending=-1
  if(result?.ok&&['on','off','denied'].includes(result.alerts))state.alerts=result.alerts
  else say(loc('Не удалось изменить настройку уведомлений. Попробуйте ещё раз.'),true)
  if(tab==='shield'){
    draw()
    if(focused&&!modal.open&&document.activeElement===document.body)$('button[data-act="alerts"]')?.focus({preventScroll:true})
  }
}
function securityPage(){
  if(!live)return `<div class="surface sheet security"><h2>${loc('Деморежим')}</h2><p>${loc('Все действия происходят на вымышленном плане.')}</p>`+
    btn('openDevices',loc('Подключить робота'),'plug','primary')+languageSelector()+'</div>'
  const option=(op,symbol,title,copy,selected,disabled=false)=>
    btn(op,'<span><strong>'+title+'</strong><small>'+copy+'</small></span>'+(selected?icon('check',22):''),
      symbol,'row access-choice',disabled||selected,'aria-pressed="'+selected+'"')
  const view=option('disable','lock',loc('Только просмотр'),
    loc('С этого Mac нельзя отправлять команды. Уборка продолжится. Чтобы снова управлять роботом, подтвердите доступ через Touch ID или пароль.'),!writable)
  const home=cloudOnly()?'':option(remote?'homeOnly':'enable','wifi',loc('По Wi-Fi дома'),
    loc('Mac отправляет команды прямо пылесосу, пока они в одной сети. Если связь пропадёт, пульт не отправит команду через интернет.'),
    writable&&!remote,!remote&&(stale||!state.local))
  const away=state.direct||cloudOnly()&&!hasFeature('knownModel')?'':option('enableRemote','cloud',cloudOnly()?loc('Через Roborock'):loc('В том числе вне дома'),
    cloudOnly()?loc('Команды проходят через серверы Roborock. Разрешение действует до конца сеанса.'):
    loc('Разрешает команды через серверы Roborock до конца сеанса. Для сценариев и смены этажа интернет нужен даже дома.'),remote,stale)
  const help=cloudOnly()?(hasFeature('knownModel')?loc('Для этой модели требуется интернет. Прямое управление по Wi-Fi недоступно.'):loc('Для этой модели можно только следить за состоянием робота.')):state.direct?loc('Вы подключились по IP. Карта и управление вне дома недоступны.'):
    loc('Для входа и загрузки карты интернет нужен в любом режиме.')
  const link=cloudOnly()?'':stale?loc('Проверяю связь с роботом.'):state.local?loc('Пылесос доступен по Wi-Fi.'):loc('Прямой связи по Wi-Fi пока нет.')
  return `<div class="surface sheet security"><section class="channels"><h2>${loc('Как управлять пылесосом')}</h2>`+
    '<p>'+link+' '+help+'</p><div class="access-options">'+view+home+away+'</div></section>'+
    alertsRow()+
    '<section class="security-row">'+icon('robot',22)+'<div><h2>'+esc(state.title)+'</h2>'+
    `<p>${loc('Сеанс закроется через 15 минут бездействия, при блокировке экрана или переходе Mac в сон.')}</p>`+
    '<div class="actions">'+(hasFeature('settings')?btn('capabilities',loc('Возможности робота'),'info','soft'):'')+btn('devices',loc('Сменить робота'),'robot','soft')+
      btn('endSession',loc('Завершить сеанс'),'exit','textbtn')+'</div></div></section>'+
    `<div class="section-title"><small>${loc('OpenVacMap 1.9.1')}`+(state.firmware?` ${loc('· Прошивка')} `+esc(state.firmware):'')+'</small>'+
      btn('forgetLogin',loc('Забыть сохранённый вход'),'lock','textbtn')+'</div>'+languageSelector()+'</div>'
}

// Take wording and order from the app. Firmware responses only select entries.
let capabilities=null
const featureGroups=localizedTable(()=>([
  [loc('Карта и комнаты'),{
    is_support_furniture:loc('Мебель на карте'),is_support_floor_edit:loc('Редактирование покрытия пола'),
    is_support_floor_direction:loc('Направление укладки пола'),is_support_quick_map_builder:loc('Быстрое построение карты'),
    is_support_backup_map:loc('Резервная копия карты'),is_support_incremental_map:loc('Обновление части карты'),
    is_multi_floor_supported:loc('Несколько этажей'),is_auto_split_segments_supported:loc('Разделение на комнаты'),
    is_room_name_supported:loc('Названия комнат'),is_order_segment_clean_supported:loc('Порядок уборки комнат'),
    is_multi_map_segment_timer_supported:loc('Расписания комнат на разных этажах')
  }],
  [loc('Ковры и уборка'),{
    is_carpet_supported:loc('Режим ковров'),is_carpet_show_on_map:loc('Ковры на карте'),
    is_map_carpet_add_support:loc('Добавление ковров вручную'),is_carpet_deep_clean_supported:loc('Глубокая чистка ковров'),
    is_setting_carpet_first_supported:loc('Ковры в первую очередь'),is_shake_mop_set_supported:loc('Настройка вибрации салфетки'),
    is_mop_path_supported:loc('Маршрут влажной уборки'),is_clean_route_fast_mode_supported:loc('Быстрый маршрут'),
    is_support_clean_estimate:loc('Оценка хода уборки')
  }],
  [loc('Управление и зарядка'),{
    is_support_custom_dnd:loc('Настройка тихих часов'),is_set_child_supported:loc('Блокировка кнопок на корпусе'),
    is_supported_valley_electricity:loc('Зарядка в часы низкого тарифа'),is_remote_supported:loc('Дистанционное управление'),
    is_video_monitor_supported:loc('Видеонаблюдение')
  }],
  [loc('Настройки совместимых станций'),{
    is_dust_collection_setting_supported:loc('Выгрузка пыли'),is_back_charge_auto_wash_supported:loc('Мойка салфетки на базе')
  }]
]))
async function showCapabilities(){
  if(!live||tab!=='shield'||busy||modal.open||!hasFeature('settings'))return
  const token=epoch,title=loc('Возможности робота')
  if(!capabilities){
    if(moving())return dialog(title,`<p>${loc('Проверьте возможности робота после уборки. Так во время уборки пульт останется доступен.')}</p>`)
    dialog(title,`<p role="status" id="reading-features">${loc('Запрашиваю список у робота…')}</p>`)
    const marker=$('#reading-features')
    const answer=await call('capabilities')
    if(token!==epoch||!live)return
    rememberFeatures(answer)
    if(!marker?.isConnected||!modal.open||tab!=='shield')return
    if(!capabilities)return dialog(title,'<p>'+esc(answer?.issue||loc('Ответа от робота пока нет. Попробуйте позже.'))+'</p>')
  }
  const groups=featureGroups.map(([group,mapping])=>{
    const rows=Object.entries(mapping).filter(([k])=>capabilities.has(k))
      .map(([,label])=>'<li>'+icon('check',16)+label+'</li>').join('')
    return rows?'<h3>'+group+'</h3><ul class="features">'+rows+'</ul>':''
  }).join('')
  dialog(title,'<p>'+esc(state.title)+(state.firmware?` ${loc('· Прошивка')} `+esc(state.firmware):'')+'</p>'+
    (groups?`<p>${loc('Эти функции указаны в прошивке. Некоторые доступны только в Roborock или с подходящей станцией.')}</p>`+groups:
      `<p>${loc('В ответе робота «OpenVacMap» не распознала знакомых функций.')}</p>`)+
    `<p class="hint">${loc('Проверка не меняет настройки. Робот может поддерживать и функции, которых нет в списке.')}</p>`)
}
