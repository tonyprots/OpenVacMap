'use strict'
// Show only actions relevant to the task. Forms enforce the same
// limits as the signed resource and the native confirmation dialog.
function commandProblem(item){
  if(!live)return loc('Нет подключения к роботу.')
  if(item.cloud&&state.direct)return loc('Подключитесь через аккаунт Roborock.')
  if(item.local&&!state.local)return loc('Подключите Mac и робота к одной сети Wi-Fi.')
  if(item.cloud==='write'&&!remote)return loc('Эта команда идёт через Roborock. В разделе «Доступ» разрешите управление вне дома.')
  if(item.write&&!state.local&&!remote)return loc('Подключитесь к домашней сети Wi-Fi или разрешите управление вне дома в разделе «Доступ».')
  if(item.fields?.floor&&!Number.isInteger(state.floor))return loc('Робот не подтвердил текущий этаж.')
  if(item.fields?.room&&!roomsReady())return loc('Обновите список комнат на карте.')
  return ''
}
let lastOptionRead=0
async function readSetting(name){
  const item=commandCatalog[name]
  if(item?.write!==false||item.fields)return null
  const issue=commandProblem(item)
  if(issue)return {issue}
  // The driver spaces settings reads one second apart. Skip the request
  // if the user has since closed the dialog or changed screens.
  const marker=$('.opt-progress'),pause=1050-(now()-lastOptionRead)
  if(pause>0)await new Promise(resolve=>setTimeout(resolve,Math.min(pause,1050)))
  if(!live||!modal.open||!marker?.isConnected)return null
  lastOptionRead=now()
  return call('readCommand',{name,args:{}})
}
function showReadError(title,answer,retry,extra=''){
  dialog(title,optionBody('<p role="alert">'+esc(answer?.issue||loc('Нет ответа от робота.'))+'</p>'+
    btn(retry,loc('Повторить'),'refresh','soft')+extra))
}
function dataRows(details){
  const roomName=id=>state.rooms.find(r=>r.id===Number(id))?.name||`${loc('Комната')} `+id
  const rows=Object.entries(details).map(([label,value])=>{
    const room=label.match(/^Комната (\d+)$/)
    if(label==='Порядок комнат'&&/^\d+( → \d+)*$/.test(value))value=value.split(' → ').map(roomName).join(' → ')
    return '<div><dt>'+esc(room?roomName(room[1]):deviceText(label))+'</dt><dd>'+esc(label==='Порядок комнат'?value:deviceText(value))+'</dd></div>'
  }).join('')
  return rows?'<div class="cmd-result"><dl>'+rows+'</dl></div>':''
}
async function preference(key){
  if(!Object.hasOwn(preferences,key)||!prefLink(key))return
  const [title,,source,write]=preferences[key]
  const parent=optionContext?.pane
  const waiting=progressDialog(title)
  const result=await readSetting(source)
  if(!waiting())return
  if(!result?.ok)return showReadError(title,result,'pref:'+key,optionBack(parent))
  const details=result.details||{}
  optionContext={pane:parent,pref:key,details}
  const actions=[]
  if(key==='volume')actions.push(settingLink('TEST_SOUND_VOLUME',loc('Проверить звук'),'sound'))
  if(key==='quiet'||key==='charge'){
    if(details['Режим']==='Вкл.')actions.push(settingLink(key==='quiet'?'CLOSE_DND_TIMER':'CLOSE_VALLEY_ELECTRICITY_TIMER',
      key==='quiet'?loc('Отключить тихие часы'):loc('Отключить отложенную зарядку'),'time'))
    if(key==='quiet'&&supports('is_support_custom_dnd')&&state.hardware?.collect&&state.hardware?.dry)
      actions.push(settingLink('SET_DND_TIMER_ACTIONS',loc('Что отключать ночью'),'moon'))
  }
  if(key==='custom'||key==='order'||key==='firmware'||!write){
    const labels={custom:loc('Настроить комнату'),order:loc('Поставить комнату первой'),firmware:loc('Автообновление')}
    const body=dataRows(details)||`<p>${loc('Расписаний в облаке пока нет.')}</p>`
    return dialog(title,optionBody(optionBack(parent)+body+(write?btn('cmd:'+write,labels[key],'edit','soft'):'')))
  }
  commandDialog(write,{},'',{title,details,actions:actions.join('')})
}
function allowedVariant(name,key,id){
  const n=Number(id)
  if(key==='fan')return modes('fan').includes(n)
  if(key==='water')return state.hardware?.waters?.includes(n)===true
  if(key==='route')return mopRoutes.includes(n)
  if(name==='SET_CLEAN_MOTOR_MODE'&&n===4)return roomsReady()
  if(name==='SET_COLLISION_AVOID_STATUS')return supports('is_two_gears_no_collision_supported')===(n>1)
  if(name==='SET_DUST_COLLECTION_SWITCH_STATUS'&&n===2)return supports('is_auto_collection_2_supported')
  if(name==='SET_WASH_TOWEL_MODE'){
    if(n===10)return supports('is_dirty_replenish_clean_supported')
    if(n===8)return supports('is_super_deep_wash_supported')&&!supports('is_dirty_replenish_clean_supported')
  }
  if(name==='APP_SET_DRYER_STATUS')return n===(state.hardware?.drying?0:1)
  return true
}
function commandForm(name,item,fixed,details){
  const fields=item.fields||{}, rows=[]
  for(const [key,[label,low,high]] of Object.entries(fields)){
    if(key==='floor'||Object.hasOwn(fixed,key)){
      const value=key==='floor'?state.floor:fixed[key]
      rows.push('<input type="hidden" name="'+key+'" value="'+esc(value)+'">')
      continue
    }
    const attr='name="'+key+'" required'
    let control
    if(key.endsWith('minute'))continue
    if(key.endsWith('hour')&&fields[key.replace('hour','minute')]){
      const title=key==='hour'?'Время':key==='start_hour'?'Начало':'Окончание'
      const value=details[title==='Окончание'?'Конец':title]
      rows.push('<label>'+commandText(title)+'<input type="time" step="60" value="'+esc(value||'')+'" '+attr+'></label>')
      continue
    }
    if(low==='text'){
      rows.push('<label>'+esc(commandText(label))+'<input type="text" autocomplete="off" spellcheck="false" maxlength="'+high+
        '" pattern="[a-zA-Z0-9 \\-]+" '+attr+`><small>${loc('Латинские буквы, цифры, пробелы и дефис. До')} `+high+' '+words(high,loc('символа'),loc('символов'),loc('символов'))+'.</small></label>')
      continue
    }
    const values=key==='room'?Object.fromEntries(state.rooms.map(r=>[r.id,r.name])):high===undefined?low:null
    if(values){
      const selected=key==='room'&&chosen.length===1?String(chosen[0]):key==='route'&&name==='SET_MOP_MODE'?String(state.hardware?.mopRoute):null
      const options=Object.entries(values).filter(([id])=>allowedVariant(name,key,id))
        .map(([id,text])=>'<option value="'+esc(id)+'"'+(selected===id||details[label]===text?' selected':'')+'>'+esc(key==='room'?text:commandText(text))+'</option>').join('')
      control='<select '+attr+`><option value="">${loc('Выберите…')}</option>`+options+'</select>'
    }else if(name==='CHANGE_SOUND_VOLUME'){
      const value=parseInt(details['Громкость'],10)
      if(!Number.isInteger(value)||value<0||value>100)return ''
      control='<output>'+value+' %</output><input type="range" min="0" max="100" step="1" value="'+value+'" '+attr+'>'
    }else{
      control='<input type="number" step="1" min="'+low+'" max="'+high+'" placeholder="'+low+'–'+high+'" '+attr+'>'
    }
    rows.push('<label>'+esc(commandText(label))+control+'</label>')
  }
  return rows.join('')
}
document.addEventListener('input',event=>{
  if(event.target.matches('.cmd-form input[type=range]'))event.target.previousElementSibling.textContent=event.target.value+' %'
  if(event.target.matches('.cmd-form [name=water]')){
    const route=$('.cmd-form [name=route]'),dry=event.target.value==='200'
    if(!route)return
    for(const option of route.options)option.disabled=dry&&option.value!=='300'
    if(dry)route.value='300'
  }
})
function commandDialog(name,fixed={},subject='',options={}){
  const item=commandCatalog[name]
  if(item?.write!==true||!modal.open)return
  const context=optionContext
  if(item.source&&fixed.choice===undefined){
    const id=context?.choice
    if(!id||!Object.hasOwn(context.choices,id))return
    fixed={choice:id}
    subject=context.choices[id].replace(/^\d+\. /,'')
  }
  if(item.source&&(!context?.choices||!Object.hasOwn(context.choices,fixed.choice)))return
  const title=esc(options.title||commandText(item.title.replace(' · изменить',''))), problem=commandProblem(item)
  if(problem)return dialog(title,optionBody('<p>'+esc(problem)+'</p>'+btn('connectionOptions',loc('Открыть доступ'),'shield','soft')))
  const fields=commandForm(name,item,fixed,options.details||{})
  if(item.fields&&!fields)return dialog(title,`<p>${loc('Робот не подтвердил текущее значение.')}</p>`)
  let note=commandText(item.note)
  if(name==='SET_COLLISION_AVOID_STATUS')note=''
  if(name==='SET_CUSTOMIZE_CLEAN_MODE')note=loc('Робот сохранит настройки. Чтобы применить их, выберите режим «По комнатам».')
  const details=options.details||{}
  const summary=options.title&&details['Режим']?`<p>${loc('Сейчас')} `+(details['Режим']==='Вкл.'?loc('включено'):loc('выключено'))+'</p>':''
  const contextInfo=(subject?'<p class="time-label">'+esc(item.source==='GET_TIMER'?deviceText(subject):subject)+'</p>':'')+summary+(note?'<p>'+esc(note)+'</p>':'')
  dialog(title,optionBody(optionBack(context?.pane)+contextInfo+
    '<div class="cmd-form" data-name="'+name+'">'+fields+'<p class="error" role="alert" hidden></p>'+
    btn('sendCmd:'+name,loc('Перейти к подтверждению'),'','primary')+'</div>'+optionBlock('',options.actions)))
}
function commandResult(name,answer){
  const item=commandCatalog[name], title=esc(commandText(item.title.replace(' · изменить','')))
  const details=dataRows(answer.details||{})
  const message=name==='TEST_SOUND_VOLUME'?loc('Запрос на проверку звука отправлен.'):
    name.startsWith('APP_')?loc('Робот принял запрос.'):loc('Настройки сохранены.')
  dialog(title,optionBody('<p role="status">'+message+'</p>'+details+optionBack(optionContext?.pane)))
}
async function commandAction(op,key){
  const token=epoch,choice=revision,floor=state.floor,origin=tab
  const same=()=>token===epoch&&live&&tab===origin&&choice===revision&&state.floor===floor&&!editor
  if(op!=='sendCmd'){
    const trigger=Array.from(document.querySelectorAll('button[data-act]')).find(el=>
      el.dataset.act===op+':'+key&&!el.disabled&&(!modal.open||modal.contains(el)))
    if(!trigger||waiting)return
    if(statusFlight||mapFlight){
      const inModal=modal.contains(trigger)
      waiting=true
      try{await (statusFlight||mapFlight)}finally{if(token===epoch)waiting=false}
      if(!same()||inModal&&!trigger.isConnected)return
    }
    if(busy)return say(loc('Дождитесь ответа робота.'))
    if(op==='pane')return openPane(key)
    if(op==='pref')return preference(key)
    if(op==='pickMode')return selectMode(key)
    if(op==='cmd')return commandDialog(key)
    return pickedItem(op,key)
  }
  const item=commandCatalog[key],form=$('.cmd-form')
  if(!form||form.hidden||!modal.open||form.dataset.name!==key||!live||item?.write!==true||waiting||form.querySelector('button').disabled)return
  const valid=()=>same()&&modal.open&&form.isConnected
  const error=text=>{
    const el=form.querySelector('[role=alert]')
    el.textContent=text;el.hidden=false
  }
  const args={}
  for(const field of form.querySelectorAll('input,select')){
    if(!field.reportValidity())return
    if(field.type==='time'){
      const [hour,minute]=field.value.split(':').map(Number)
      args[field.name]=hour;args[field.name.replace('hour','minute')]=minute
    }else if(field.type==='text'){
      if(field.value.trim()!==field.value)return error(loc('Уберите пробелы в начале и конце названия.'))
      args[field.name]=field.value
    }else args[field.name]=Number(field.value)
  }
  const button=form.querySelector('button'), title=button.textContent
  button.disabled=true
  try{
    if(statusFlight||mapFlight)await (statusFlight||mapFlight)
    if(!valid())return
    if(busy)return error(loc('Дождитесь завершения предыдущего запроса.'))
    if(stale||now()-lastRead>35000)await status()
    if(!valid())return
    if(stale)return error(loc('Не удалось подтвердить состояние робота.'))
    if(commandProblem(item))return error(commandProblem(item))
    if(!writable&&!await unlock())return error(loc('Управление не разрешено.'))
    if(!valid()||!writable)return
    button.textContent=loc('Жду подтверждения…')
    for(const field of form.querySelectorAll('input,select'))field.disabled=true
    const result=await call('writeCommand',{name:key,args})
    if(token!==epoch||!live||result?.cancelled)return
    stale=true;nextRead=now()+1200
    if(['LOAD_MULTI_MAP','SET_SEGMENT_GROUND_MATERIAL','APP_START_BUILD_MAP','NAME_SEGMENT'].includes(key)){
      frame=null;resetZones(true);resetChoice();queueMap();draw()
    }
    if(!form.isConnected||!modal.open)return
    if(!result?.ok){
      if(item.source)return showReadError(loc('Обновите список'),result,'pane:'+optionContext.pane)
      return error(result?.issue||loc('Не удалось получить ответ.'))
    }
    if(['APP_SPOT','execute_scene','APP_START_BUILD_MAP','APP_RC_START','APP_RC_END'].includes(key)){
      cancel();await handle('tab:map');queueMap();return
    }
    if(['SET_TIMER','UPD_TIMER','DEL_TIMER'].includes(key)){
      return openPane('timers')
    }
    if(key==='APP_RC_MOVE'||key==='APP_RC_STOP')return openPane('drive')
    commandResult(key,result)
  }finally{
    if(form.isConnected){
      for(const field of form.querySelectorAll('input,select'))field.disabled=false
      button.disabled=false;button.textContent=title
    }
  }
}
