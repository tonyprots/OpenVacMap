'use strict'
// Draw monthly totals only. The export has no access to names or maps.
function drawReport(canvas,m,period,code,preview){
  const c=canvas.getContext('2d')
  const rtl=code==='ar',ink='#192331',faded='#516072',accent='#195ac6'
  const value=n=>n.toLocaleString(code,{maximumFractionDigits:1})
  const text=(message,x,y,size,weight,color=ink,width=1250)=>{
    c.font=weight+' '+size+'px system-ui, sans-serif'
    c.fillStyle=color;c.direction=rtl?'rtl':'ltr';c.textAlign=rtl?'right':'left'
    c.fillText(message,rtl?1440-x:x,y,width)
  }
  c.fillStyle='#fff';c.fillRect(0,0,1440,1080)
  text(loc('Отчёт за месяц')+(preview?' · '+loc('Деморежим'):''),84,106,38,500,accent)
  text(periodTitle(m),80,222,90,600)
  const metrics=[[loc('Уборок'),value(period.runs.length)],[loc('Убрано'),value(period.area)+' '+loc('м²')],
    [loc('Время'),value(period.seconds/3600)+' '+loc('ч')]]
  metrics.forEach(([label,score],i)=>{
    text(label,84+i*430,350,34,500,faded,390)
    text(score,82+i*430,443,70,600,ink,388)
  })
  const values=period.byDay.map(rows=>calendarTotal(rows,'area'))
  const unit=1260/values.length,max=Math.max(...values,1)
  text(loc('Площадь')+' · '+loc('м²'),84,556,34,500,faded)
  values.forEach((v,i)=>{
    const x=90+(rtl?values.length-i-1:i)*unit
    const h=v?Math.max(7,v/max*190):4
    c.fillStyle=v?accent:'#d8e0e8'
    c.beginPath();c.roundRect(x+4,780-h,unit-8,h,Math.min(7,h/2));c.fill()
    if(i===0||i===values.length-1||((i+1)%5===0&&values.length-i>3)){
      c.font='500 26px system-ui, sans-serif';c.textAlign='center';c.fillStyle=faded
      c.fillText(value(i+1),x+unit/2,825)
    }
  })
  text(loc('Дней с уборкой')+' · '+value(period.active)+'     '+loc('Завершено')+' · '+value(period.finished)+
    '     '+loc('Прервано')+' · '+value(period.runs.length-period.finished),84,933,36,500)
  text(loc('Итоги по загруженным записям.')+(incomplete?' '+loc('Робот передал не все записи.'):''),
    84,1015,30,400,faded)
}
function showMonthReport(){
  if(!Number.isInteger(monthKey)||modal.open)return
  const p=Journal.period(records(),monthKey)
  if(!p.runs.length)return
  const label=esc(periodTitle(monthKey)+' · '+loc('Уборок')+' '+num(p.runs.length)+' · '+num(p.area)+' '+loc('м²')+
    ' · '+durationText(p.seconds)+' · '+loc('Дней с уборкой')+' '+p.active+' · '+loc('Завершено')+' '+p.finished)
  dialog(loc('Отчёт за месяц'),`<div class="report-body"><canvas width="1440" height="1080" role="img" aria-label="${label}" id="report"></canvas>
    <p>${loc('В отчёте нет карты, имени робота и названий комнат.')}</p>
    ${!demo&&bridge?btn('saveReport',loc('Сохранить PNG'),'save','primary'):''}<p id="export-message" role="status" hidden></p></div>`)
  drawReport($('#report'),monthKey,p,language,!!demo)
}
async function saveMonthReport(){
  const target=$('#report'),button=$('[data-act="saveReport"]')
  if(!live||!bridge||!modal.open||!target||!button||button.disabled)return
  const token=epoch
  button.disabled=true
  try{
    const date=Journal.date(monthKey),month=date.getFullYear()*100+date.getMonth()+1
    const png=target.toDataURL('image/png').split(',')[1]
    const result=await bridge.postMessage({op:'saveReport',month,png})
    if(!result?.cancelled&&target.isConnected&&token===epoch){
      $('#export-message').hidden=false
      $('#export-message').textContent=result?.ok?loc('Отчёт сохранён.'):loc('Не удалось сохранить отчёт.')
    }
  }catch{
    if(target.isConnected&&token===epoch){
      $('#export-message').hidden=false
      $('#export-message').textContent=loc('Не удалось сохранить отчёт.')
    }
  }finally{button.disabled=false}
}
