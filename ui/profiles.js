'use strict'
// A preset prepares settings and optional rooms. Starting is always a separate action.
const profiles = localizedTable(()=>([
  {name:loc('На каждый день'),symbol:'home',fan:102,water:202},
  {name:loc('Тихая'),symbol:'moon',fan:101,water:201},
  {name:loc('Только пылесос'),symbol:'fan',fan:102,water:200},
  {name:loc('Тщательная'),symbol:'water',fan:103,water:203}
]))
let personal=[], pickedPreset=''
const validRef = r => typeof r==='string'&&/^[a-f0-9]{32}$/.test(r)
const validPair = p => Number.isInteger(p?.fan) && modes('fan').includes(p.fan) &&
  Number.isInteger(p.water) && p.water>=200 && p.water<=203 && (state.hardware||modelCatalog[state.model])?.waters?.includes(p.water)
const samePair = (a,b) => a.fan===b.fan && a.water===b.water
function readPresets(values){
  if(!Array.isArray(values))return []
  return values.slice(0,12).filter(p=>validPair(p)&&typeof p.name==='string'&&p.name.length<=32&&
    p.name===clean(p.name).trim()&&p.name&&[1,2,3].includes(p.passes)&&Array.isArray(p.refs)&&
    (p.refs.length||p.passes===1)&&p.refs.length<=63&&p.refs.every(validRef)&&new Set(p.refs).size===p.refs.length)
}
function roomRef(id){
  if(demo)return String(id).padStart(32,'0')
  const ref=state.roomRefs?.[id]
  return !stale&&!state.roomsStale&&state.floor!==null&&validRef(ref)?ref:null
}
function roomsFor(p){
  if(!p.refs?.length)return []
  const matches=p.refs.map(ref=>state.rooms.find(r=>roomRef(r.id)===ref))
  return matches.every(Boolean)?matches:null
}
function profileChoices(){return [...profiles,...personal]}
function currentProfile(){
  if(state.customRoute)return state.profileBlock==='rooms'?loc('По комнатам'):loc('На роботе')
  const active=p=>samePair(p,state)&&(!p.refs?.length||
    scope==='rooms'&&passes===p.passes&&chosen.length===p.refs.length&&roomsFor(p)?.every(r=>chosen.includes(r.id)))
  return personal.find(p=>p.name===pickedPreset&&active(p))?.name||profiles.find(active)?.name||personal.find(active)?.name||
    (state.fan===106||state.water===204?loc('По комнатам'):!fans[state.fan]||!water[state.water]?loc('Нет данных'):loc('Вручную'))
}
function profileProblem(){
  if(unavailable())return loc('Перед применением пресета обновите данные о роботе.')
  if(!['idle','charging'].includes(state.state)||state.profileBlock==='busy')
    return loc('Применить пресет можно после завершения уборки, когда робот ждёт или заряжается.')
  if(state.profileBlock==='rooms'||state.fan===106||state.water===204)
    return loc('Сейчас действуют настройки по комнатам. Для пресета выберите общий режим уборки.')
  if(state.profileBlock==='auto')return loc('Сейчас режим выбирает робот. Для пресета выберите общий режим уборки.')
  if(state.profileBlock==='unconfirmed')return loc('Робот пока не подтвердил завершение задания. Обновите состояние.')
  if(state.customRoute)return loc('Текущий маршрут мойки несовместим с пресетами. В Roborock выберите стандартный маршрут.')
  if(!validPair(state)||state.profileAllowed===false)
    return loc('Робот не подтвердил обычную мощность и мойку. Проверьте обе настройки на пульте.')
  return ''
}
function presetSummary(p){
  const waterText=p.water===200?loc('Без мойки'):water[p.water]+` ${loc('мойка')}`
  const rooms=roomsFor(p)
  const target=!rooms?loc('Нужно выбрать комнаты заново'):rooms.length?
    rooms.map(r=>r.name).join(', ')+' · '+p.passes+'×':''
  return '<small>'+esc(fans[p.fan]+' · '+waterText)+'</small>'+(target?'<small>'+esc(target)+'</small>':'')
}
function showProfiles(){
  const issue=profileProblem()
  const current=currentProfile()
  const entry=(p,i)=>{
    if(!validPair(p))return ''
    const own=i>=profiles.length
    const selected=!state.customRoute&&p.name===current&&samePair(p,state)
    const detail='<span><strong>'+esc(p.name)+'</strong>'+presetSummary(p)+'</span>'
    const button=btn('applyProfile:'+i,detail+(selected?icon('check',20):''),p.symbol||'tune',
      'row profile',false,'aria-pressed="'+selected+'"')
    return '<div class="preset-line">'+button+(own?tool('editProfile:'+i,'edit',loc('Изменить пресет «')+esc(p.name)+(language==='ru'?'»':'”')):'')+'</div>'
  }
  dialog(loc('Пресеты уборки'),btn('editProfile',personal.length>=12?loc('Сохранено 12 пресетов'):loc('Создать пресет'),'plus','soft custom',personal.length>=12)+
    (issue?'<p class="hint">'+issue+` ${loc('Создавать пресеты можно сейчас.')}</p>`:'')+
    (personal.length?`<h3>${loc('Мои')}</h3><div class="profiles">`+personal.map((p,i)=>entry(p,i+profiles.length)).join('')+'</div>':'')+
    `<h3>${loc('Готовые')}</h3><div class="profiles">`+profiles.map(entry).join('')+'</div>'+
    (live&&['rooms','auto'].includes(state.profileBlock)?optionRow('pane:clean',loc('Режим уборки'),'layers'):'')+
    (live&&!state.direct?optionRow('pane:scenes',loc('Сценарии Roborock'),'cloud'):'')+
    (!issue?`<p class="hint">${loc('Пресет меняет настройки. Чтобы начать уборку, нажмите кнопку на пульте.')}</p>`:''))
}
function editProfile(i){
  const existing=personal[i-profiles.length]
  if(!existing&&personal.length>=12)return showProfiles()
  const source=existing||(validPair(state)?state:profiles[0])
  const field=(title,key,values)=>'<label>'+title+'<select id="custom-'+key+'">'+
    Object.entries(values).map(([v,name])=>'<option value="'+v+'"'+(source[key]===Number(v)?' selected':'')+'>'+name+'</option>').join('')+'</select></label>'
  const selected=existing?roomsFor(existing):scope==='rooms'?state.rooms.filter(r=>chosen.includes(r.id)):[]
  const available=state.rooms.filter(r=>roomRef(r.id))
  const rooms=available.map(r=>'<label class="preset-room"><input type="checkbox" value="'+r.id+'" '+
    (selected?.some(s=>s.id===r.id)?'checked':'')+'><span>'+esc(r.name)+'</span></label>').join('')
  const settings=available.length?`<fieldset><legend>${loc('Комнаты')}</legend><div class="preset-rooms">`+rooms+'</div>'+
    `<label id="preset-passes">${loc('Проходы')}<select id="custom-passes">`+[1,2,3].map(n=>
      '<option value="'+n+'"'+(n===(existing?.passes||passes)?' selected':'')+'>'+n+'×</option>').join('')+'</select></label></fieldset>':''
  const hint=live?loc('На Mac сохранятся название, настройки и привязка к выбранным комнатам. План не сохраняется.'):
    loc('Пресеты сохранятся до выхода из демо.')
  const buttons=btn('profiles',loc('Назад'),'','soft')+btn('saveProfile'+(existing?':'+i:''),loc('Сохранить'),'','primary')
  dialog(existing?loc('Изменить пресет'):loc('Новый пресет'),'<div class="profile-editor">'+
    `<label>${loc('Название')}<input id="custom-name" value="`+esc(existing?.name||'')+`" placeholder="${loc('После ужина')}" maxlength="32" autocomplete="off" spellcheck="false"></label>`+
    field(loc('Мощность'),'fan',Object.fromEntries(modes('fan').map(k=>[k,fans[k]])))+
    field(loc('Влажная уборка'),'water',Object.fromEntries([200,201,202,203].filter(k=>(state.hardware||modelCatalog[state.model])?.waters?.includes(k)).map(k=>[k,water[k]])))+
    settings+'<p id="preset-destination"></p><p>'+hint+'</p><p class="error" id="preset-error" role="alert"></p></div>'+
    '<div class="actions">'+buttons+'</div>'+
    (existing?btn('removePreset:'+i,loc('Удалить пресет'),'trash','textbtn remove-preset'):''))
  function update(){
    const count=modal.querySelectorAll('.preset-room input:checked').length
    if($('#preset-passes'))$('#preset-passes').hidden=!count
    $('#preset-destination').textContent=count?loc('Пресет выделит эти комнаты на пульте. Уборку запустите отдельно.'):
      !selected?loc('Прежние комнаты недоступны. Выберите комнаты заново.'):
      loc('Без комнат пресет меняет только мощность и мойку. Выбор на карте сохранится.')
  }
  modal.querySelectorAll('.preset-room input').forEach(box=>box.addEventListener('change',update))
  update()
  $('#custom-name').focus({preventScroll:true})
}
function presetError(text){
  const target=$('#preset-error')
  if(!target)return say(text,true)
  target.textContent=text
  target.scrollIntoView({block:'nearest'})
}
async function rememberProfile(i){
  const existing=personal[i-profiles.length]
  if(!$('#custom-name')||!modal.open)return
  const name=clean($('#custom-name').value).trim()
  const refs=Array.from(modal.querySelectorAll('.preset-room input:checked'),e=>roomRef(Number(e.value)))
  if(!name)return presetError(loc('Введите название пресета.'))
  if(profileChoices().some(p=>p!==existing&&p.name.toLowerCase()===name.toLowerCase()))
    return presetError(loc('Такое название уже есть. Выберите другое.'))
  if(refs.some(r=>!validRef(r))||!refs.length&&existing&&!roomsFor(existing))
    return presetError(loc('Прежние комнаты недоступны. Обновите список или выберите комнаты заново.'))
  const record={name,fan:Number($('#custom-fan').value),water:Number($('#custom-water').value),
    passes:refs.length?Number($('#custom-passes').value):1,refs}
  if(!readPresets([record]).length)return presetError(loc('Проверьте параметры пресета.'))
  const token=epoch, form=$('#custom-name')
  if(live){
    const result=await call('saveProfile',{previous:existing?.name||'',record})
    if(token!==epoch)return
    if(!result||!Array.isArray(result.presets)){
      if(form.isConnected)presetError(loc('Сохранить не удалось. Проверьте комнаты и повторите попытку.'))
      return
    }
    personal=readPresets(result.presets)
  }else if(existing)personal[i-profiles.length]=record
  else personal.push(record)
  if(existing&&pickedPreset===existing.name)pickedPreset=''
  updatePanel()
  if(modal.open&&form.isConnected)showProfiles()
}
async function removeProfile(i,confirmed){
  const p=personal[i-profiles.length]
  if(!p)return
  if(!confirmed)return dialog(loc('Удалить пресет?'), '<p>'+(language==='ru'?'«':'“')+esc(p.name)+`${loc('» исчезнет из списка на этом Mac. Настройки пылесоса останутся прежними.')}</p>`+
    '<div class="actions">'+btn('editProfile:'+i,loc('Отмена'),'','soft')+btn('deleteProfile:'+i,loc('Удалить'),'trash','soft remove-preset')+'</div>')
  const token=epoch, current=$('#modal-title')
  if(live){
    const result=await call('deleteProfile',{name:p.name})
    if(token!==epoch)return
    if(!result||!Array.isArray(result.presets)){
      if(current?.isConnected)cancel()
      return
    }
    personal=readPresets(result.presets)
  }else personal.splice(i-profiles.length,1)
  if(pickedPreset===p.name)pickedPreset=''
  updatePanel()
  if(current?.isConnected)showProfiles()
}
async function applyProfile(i){
  const p=profileChoices()[i]
  if(!p||tab!=='map'||!modal.open)return
  const token=epoch
  if(live&&(stale||now()-lastRead>35000)){
    const current=$('#modal-title')
    await status()
    if(token!==epoch||!current?.isConnected||tab!=='map')return
  }
  const problem=profileProblem(), rooms=roomsFor(p)
  if(problem||!rooms){
    const help=problem||loc('Карта или список комнат изменились. Выберите комнаты заново в настройках пресета.')
    return dialog(esc(p.name),'<p>'+help+'</p><div class="actions">'+btn('profiles',loc('Назад'),'','soft')+
      (i>=profiles.length?btn('editProfile:'+i,loc('Изменить'),'edit','soft'):'')+'</div>')
  }
  const ready=()=>!profileProblem()&&!!roomsFor(p)
  const choice=revision
  cancel()
  if(!samePair(p,state)&&!await action('setProfile',{fan:p.fan,water:p.water},ready))return
  if(token!==epoch||revision!==choice||tab!=='map')return
  if(rooms.length){
    resetChoice('rooms');passes=p.passes;chosen=rooms.map(r=>r.id)
    $('#panel')?.scrollTo(0,0)
  }
  pickedPreset=p.name
  draw()
  say(rooms.length?`${loc('Выбрано')} `+roomsCount(chosen.length)+loc('. Проверьте выбор перед запуском.'):loc('Пресет выбран. Уборка не запускалась.'))
}
