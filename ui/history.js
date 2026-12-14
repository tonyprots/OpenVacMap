'use strict'
// The calendar, estimates and archive belong to one session. Historical maps
// never enter frame or serve as cleaning targets.
let monthKey=null,selectedDay=0,moreOffset=null,incomplete=false,journalUpdated=0
let pastView=null,lastPastRead=0,startedPlan=null,journalDirty=false
const records=()=>demo?demo.runs:history||[]
function periodTitle(m){
  const text=Journal.date(m).toLocaleDateString(language,{month:'long',year:'numeric'})
  return text[0].toLocaleUpperCase(language)+text.slice(1)
}
const shortDate=start=>new Date(start*1000).toLocaleDateString(language,{day:'numeric',month:'short'})
function closeJournal(){
  pastView=null
}
function resetJournal(){
  closeJournal()
  startedPlan=null;journalDirty=false
  monthKey=null;selectedDay=0;moreOffset=null;incomplete=false;journalUpdated=lastPastRead=0
}
function readJournal(answer,append=false){
  if(!Array.isArray(answer?.runs))return false
  const runs=Journal.merge(append&&history?history:[],answer.runs)
  const offset=answer.nextOffset
  moreOffset=Number.isInteger(offset)&&offset>0&&offset<=50&&offset%10===0?offset:null
  incomplete=(append&&incomplete)||!!answer.partial||answer.runs.some(r=>!runs.some(v=>v.start===r?.start))
  history=runs
  journalUpdated=now()
  if(!append){monthKey=null;selectedDay=0;journalDirty=false}
  return true
}
function durationText(seconds){
  if(seconds<60)return clock(seconds)
  const mins=Math.round(seconds/60)
  return [mins>=60?num(Math.floor(mins/60),0)+' '+loc('ч'):'',mins%60?num(mins%60,0)+' '+loc('мин'):''].filter(Boolean).join(' ')
}
function planEstimate(){
  const plan=frame?.mapId&&frame.floor===state.floor&&!mapError?frame.scene:null
  const area=demo?(scope==='rooms'?state.rooms.reduce((n,r)=>n+(chosen.includes(r.id)?r.size:0),0):57):
    Journal.areaOf(plan,scope,chosen,scope==='zone'?selectedZones():[])
  return {area,seconds:Journal.estimate(records(),area,passes)}
}
// When the robot reports no percentage, use only a start confirmed by this app.
// Discard the estimate after a pause or if cleaning started from the phone.
function observeRun(update){
  if(['cleaning','returning','paused'].includes(state.state)&&['idle','charging'].includes(update.state))journalDirty=true
  if(!startedPlan)return
  const plan=startedPlan
  if(update.state!=='cleaning'||update.floor!==plan.floor||!Number.isFinite(update.seconds)||
     update.seconds<plan.elapsed||update.seconds>=plan.total||update.progressPercent===100||
     update.seconds>(now()-plan.time)/1000+60||(!plan.active&&now()-plan.time>90000)){
    startedPlan=null
    return
  }
  plan.active=true;plan.elapsed=update.seconds
}
function forecast(){
  if(!hasFeature('history')||stale)return ''
  if(state.state==='cleaning'){
    const left=Journal.remaining(state.seconds,demo?state.progress*100:state.progressPercent)??
      (startedPlan?.active?Math.max(60,startedPlan.total-startedPlan.elapsed):null)
    if(!left)return ''
    return `<p class="forecast">${icon('time',16)}<span>${loc('Осталось примерно')} ${durationText(left)} · ${loc('до')} ${fmtTime(now()+left*1000)}</span></p>`
  }
  if(!['idle','charging'].includes(state.state)||!readyChoice())return ''
  const {area,seconds}=planEstimate()
  if(seconds)return `<p class="forecast">${icon('time',16)}<span>${loc('Примерно')} ${durationText(seconds)} · ${loc('до')} ${fmtTime(now()+seconds*1000)}</span></p>`
  if(!area)return ''
  if(history===null&&live)return btn('estimate',busy==='history'?loc('Получаю данные…'):loc('Оценить время по истории'),'time','forecast textbtn',!!busy&&busy!=='status')
  return `<p class="forecast">${loc('Для прогноза нужны три завершённые уборки от 5 м².')}</p>`
}
async function requestJournal(more=false){
  if(!live||busy||!hasFeature('history')||more&&moreOffset===null)return
  const ticket=epoch,active=tab
  if(journalUpdated&&now()-journalUpdated<2100)return say(loc('История только что обновилась.'))
  failure=''
  const load=call('history',more?{offset:moreOffset}:{})
  draw()
  const result=await load
  if(ticket!==epoch||!live)return
  if(!readJournal(result,more)&&active===tab&&(tab==='map'||history))say(failure||loc('Нет ответа от робота.'),true)
  if(!modal.open&&(tab==='map'||tab==='history'))draw()
}
const calendarTotal=(items,k)=>items.reduce((sum,r)=>sum+r[k],0)
function calendar(m,month){
  const first=(Journal.date(m).getDay()+6)%7
  const week=Array.from({length:7},(_,i)=>new Date(2024,0,1+i).toLocaleDateString(language,{weekday:'short'}))
  const values=month.byDay.map(day=>calendarTotal(day,chart))
  const peak=Math.max(1,...values)
  const today=new Date()
  const body=month.byDay.map((items,i)=>{
    const date=Journal.date(m,i+1)
    if(!items.length)return '<span class="no-run">'+num(i+1,0)+'</span>'
    const amount=num(chart==='area'?values[i]:values[i]/60,0)+' '+(chart==='area'?loc('м²'):loc('мин'))
    const text=esc(date.toLocaleDateString(language,{dateStyle:'long'})+' · '+amount)
    const attrs=`aria-pressed="${selectedDay===i+1}" aria-label="${text}" title="${text}"`+
      (Journal.day(date)===Journal.day(today)?' aria-current="date"':'')
    const line=`<i aria-hidden="true" style="width:${Math.max(14,Math.round(values[i]/peak*86))}%"></i>`
    return btn('jourDay:'+(i+1),num(i+1,0)+line,'','run-day',false,attrs)
  }).join('')
  return `<section class="calendar">
    <div class="section-title"><h3>${loc('Календарь')}</h3><div class="segment">${['area','seconds'].map(k=>btn('chart:'+k,k==='area'?loc('м²'):loc('мин'),'','',false,'aria-pressed="'+(chart===k)+'"')).join('')}</div></div>
    <div class="month-grid">${week.map(x=>'<small>'+esc(x)+'</small>').join('')}${'<span></span>'.repeat(first)}${body}</div>
    <p class="journal-note">${chart==='area'?loc('Длина полоски показывает площадь уборки за день.'):loc('Длина полоски показывает время уборки за день.')}</p></section>`
}
function monthRuns(month){
  const list=selectedDay?month.byDay[selectedDay-1]:month.runs
  const title=selectedDay&&list.length?shortDate(list[0].start):loc('Уборки')
  const rows=list.map(r=>{
    const stamp=shortDate(r.start)+' · '+fmtTime(r.start*1000)
    const info=`<span class="run-info"><strong>${stamp}</strong><small>${durationText(r.seconds)} · ${r.complete?loc('Завершена'):loc('Прервана')}</small></span><b>${num(r.area)} ${loc('м²')}</b>`
    return r.canMap?btn('past:'+r.start,info+icon('next',16),'','run-link',false,'aria-label="'+esc(loc('Карта уборки')+' · '+stamp+' · '+num(r.area)+' '+loc('м²'))+'"'):
      '<div class="run-link">'+info+'</div>'
  }).join('')
  return `<section class="run-list"><div class="section-title"><h3 id="runs-title">${title}</h3>
    ${selectedDay?btn('jourDay:0',loc('Весь месяц'),'','textbtn'):list.some(r=>r.canMap)?btn('heat',loc('Тепловая карта'),'layers','textbtn'):''}</div>
    <div class="run-items" tabindex="0" role="region" aria-labelledby="runs-title" data-period="${monthKey}/${selectedDay}">${rows||'<p class="journal-note">'+loc('За этот месяц записей нет.')+'</p>'}</div></section>`
}
function historyPage(runs){
  const more=moreOffset!==null?btn('older',busy==='history'?loc('Получаю данные…'):loc('Загрузить ещё'),'history','soft',busy==='history'):''
  if(!runs.length)return `<section class="surface empty"><h2>${incomplete?loc('Нет данных'):loc('Пока нет уборок')}</h2><p>${incomplete?loc('Робот передал не все записи.'):loc('Здесь появятся последние записи робота.')}</p>${more}</section>`
  const last=Journal.month(new Date(runs.at(-1).start*1000))
  const first=Journal.month(new Date(runs[0].start*1000))
  if(monthKey===null||monthKey<last||monthKey>first)monthKey=first
  const month=Journal.period(runs,monthKey)
  const tabs=`<div class="month-nav">${tool('month:-1','back',loc('Предыдущий месяц'),monthKey<=last)}
      <h2>${esc(periodTitle(monthKey))}</h2>${tool('month:1','next',loc('Следующий месяц'),monthKey>=first)}</div>`
  const total=metric(loc('Уборок'),num(month.runs.length),'')+metric(loc('Убрано'),num(month.area),loc('м²'))+
    metric(loc('Время'),num(month.seconds/3600),loc('ч'))
  const note=incomplete?loc('Робот передал не все записи.'):loc('Итоги по загруженным записям.')
  return `<article class="surface sheet journal"><div class="month-heading">${tabs}
      <div class="summary">${total}</div>
      ${btn('report',loc('Отчёт за месяц'),'report','soft',!month.runs.length)}</div>
    <div class="journal-columns">${calendar(monthKey,month)}${monthRuns(month)}</div>
    <footer><span>${note} ${loc('Загружено')} · ${num(runs.length)}</span>${more}</footer></article>`
}
function journalAction(op,key){
  if(op==='estimate'){
    if(tab==='map'&&!moving())return requestJournal()
    return
  }
  if(tab!=='history'||!records().length&&op!=='older')return
  const n=Number(key)
  if(op==='older')return requestJournal(true)
  if(op==='report')return showMonthReport()
  if(op==='saveReport')return saveMonthReport()
  if(op==='past')return showRecord(n,false)
  if(op==='heat'){
    const run=Journal.period(records(),monthKey).runs.find(r=>r.canMap)
    if(run)return showRecord(run.start,true)
    return
  }
  if(op==='pastLayer')return changeLayer(key)
  if(op==='month'&&Math.abs(n)===1){monthKey+=n;selectedDay=0}
  if(op==='jourDay'&&Number.isInteger(n)&&n>=0&&n<=Journal.days(monthKey))selectedDay=selectedDay===n?0:n
  draw()
}
