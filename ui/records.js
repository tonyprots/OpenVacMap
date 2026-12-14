'use strict'
// Draw only the archived map. Color shows how recently the robot followed
// each path. A blank spot does not prove that the robot missed it.
function trail(ctx,scene,width,color){
  ctx.strokeStyle=color
  ctx.lineWidth=width
  ctx.lineJoin=ctx.lineCap='round'
  ctx.beginPath()
  for(const path of scene.paths){
    if(path.length<2)continue
    ctx.moveTo(...path[0])
    for(let i=1;i<path.length;i++)ctx.lineTo(...path[i])
  }
  ctx.stroke()
}
function ageScale(){
  return [['#134783',loc('Сегодня')],['#4085cc',loc('1–2 дня')],['#83b5df',loc('3–6 дней')],
    ['#df9863',loc('Неделя и больше')],['#e1e7eb',loc('Нет сведений')]]
}
function drawPast(view){
  const canvas=$('#record-canvas')
  const base=view.maps[0]
  if(!canvas||!base)return
  const {w,h,raster}=Journal.grid(base.scene)
  const density=Math.min(6,1400/Math.max(w,h))
  canvas.width=Math.round(w*density);canvas.height=Math.round(h*density)
  const c=canvas.getContext('2d')
  c.scale(canvas.width/w,canvas.height/h)
  const underlay=document.createElement('canvas')
  underlay.width=w;underlay.height=h
  const u=underlay.getContext('2d'),image=u.createImageData(w,h)
  const colors=[[207,223,239],[224,230,218],[235,223,206],[221,217,236],[206,228,228]]
  for(let i=0;i<raster.length;i++){
    const id=raster[i]
    if(!id)continue
    const wall=id<0||(!raster[i-1]||!raster[i+1]||!raster[i-w]||!raster[i+w])
    const rgb=wall?[79,97,117]:view.heat?[225,231,235]:colors[id%colors.length]
    image.data.set(rgb,i*4);image.data[4*i+3]=255
  }
  u.putImageData(image,0,0)
  c.imageSmoothingEnabled=false;c.drawImage(underlay,0,0)
  c.globalCompositeOperation='source-atop'
  if(view.heat){
    const today=Journal.day(new Date()),scale=ageScale()
    for(const entry of view.maps.slice().reverse()){
      const age=today-Journal.day(new Date(entry.start*1000))
      trail(c,entry.scene,6,scale[age<1?0:age<=2?1:age<=6?2:3][0])
    }
  }else{
    trail(c,base.scene,2.4,'#fff');trail(c,base.scene,1.3,'#185ab6')
  }
  c.globalCompositeOperation='source-over'
  c.fillStyle='#3e4e61'
  c.strokeStyle='#53677999';c.lineWidth=.55;c.lineCap='butt'
  c.beginPath()
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const i=y*w+x,id=raster[i]
    if(id<0){
      const start=x
      while(x+1<w&&raster[y*w+x+1]<0)x++
      c.fillRect(start,y,x-start+1,1)
    }else if(id){
      if(x&&raster[i-1]>0&&raster[i-1]!==id){c.moveTo(x,y);c.lineTo(x,y+1)}
      if(y&&raster[i-w]>0&&raster[i-w]!==id){c.moveTo(x,y);c.lineTo(x+1,y)}
    }
  }
  c.stroke()
}
function pastDialog(view){
  if(view!==pastView)return
  const {run,heat,maps,loading,attempts,skipped,error}=view,base=maps[0]
  const title=heat?loc('Тепловая карта'):shortDate(run.start)+' · '+fmtTime(run.start*1000)
  const range=base?[...new Set([shortDate(maps.at(-1).start),shortDate(base.start)])].join(' – '):''
  const summary=heat?range:num(run.area)+' '+loc('м²')+' · '+durationText(run.seconds)
  const mode=heat?loc('Тепловая карта'):loc('Маршрут')
  const body=(base?`<div class="past-switch"><div class="segment">${btn('pastLayer:route',loc('Маршрут'),'','',false,'aria-pressed="'+!heat+'"')}
    ${btn('pastLayer:heat',loc('Тепловая карта'),'','',false,'aria-pressed="'+heat+'"')}</div>
    <strong>${summary}</strong></div>
    <canvas id="record-canvas" role="img" aria-label="${mode}"></canvas>`:'')+
    (base&&heat?`<div class="heat-key">${ageScale().map(([color,label])=>'<span><i style="background:'+color+'"></i>'+label+'</span>').join('')}</div>
      <p>${loc('Цвет показывает, когда здесь проезжал робот.')} ${loc('Учтено карт')} · ${num(maps.length)}${skipped?' · '+loc('Пропущено')+' '+num(skipped):''}</p>`:'')+
    (heat&&base&&!base.archiveId?'<p>'+loc('Не удалось сверить этаж и план. Показана одна уборка.')+'</p>':'')+
    (maps.some(x=>x.partial)?'<p>'+loc('Сохранилась только часть маршрута.')+'</p>':'')+
    (loading?`<p role="status">${loc('Загружаю карты из Roborock…')} ${attempts} / ${view.target}</p>`:'')+
    (error?'<p class="error" role="alert">'+esc(error)+'</p>':'')+
    (base&&heat&&base.archiveId&&!loading&&attempts<view.candidates.length?
       btn('pastLayer:more',loc('Добавить предыдущие уборки'),'history','soft'):'')
  if(!modal.open||!$('#past-body')){
    dialog(title,'<div id="past-body">'+body+'</div>')
  }else{
    const active=document.activeElement?.dataset.act
    $('#modal-title').textContent=title
    $('#past-body').innerHTML=body
    if(active)Array.from(modal.querySelectorAll('button')).find(b=>b.dataset.act===active)?.focus({preventScroll:true})
  }
  drawPast(view)
}
async function loadPast(view){
  if(view.loading||pastView!==view)return
  const ticket=epoch,version=++view.version
  const valid=()=>ticket===epoch&&view===pastView&&version===view.version&&tab==='history'
  view.loading=true
  view.target=Math.min(view.candidates.length,view.heat?view.attempts+6:1)
  view.error=''
  pastDialog(view)
  while(valid()&&view.attempts<view.target){
    if(!demo){
      const pause=Math.min(2200,lastPastRead+2150-now())
      if(pause>0)await new Promise(r=>setTimeout(r,pause))
      if(!valid()||document.hidden||!modal.open)break
    }
    const r=view.candidates[view.attempts]
    const entry=demo?demoArchive(r):await call('recordMap',{start:r.start})
    if(ticket===epoch&&!demo)lastPastRead=now()
    if(!valid())return
    view.attempts++
    const ok=entry?.start===r.start&&window.validMapPaths(entry?.scene?.paths)&&
      entry.scene.paths.some(p=>p.length>1)&&Journal.grid(entry.scene)
    if(ok&&(!view.maps.length||Journal.compatible(view.maps[0],entry))){
      if(!view.maps.length)view.run=r
      view.maps.push(entry)
    }else{
      view.skipped++
      const unavailable=loc('Робот не передал карту этой уборки с маршрутом.')
      if(!view.heat||entry?.issue&&entry.issue!==unavailable||!view.maps.length&&view.attempts===view.target){
        view.error=entry?.issue||loc('Робот не передал карту этой уборки с маршрутом.')
        break
      }
    }
    if(view.maps.length&&!view.maps[0].archiveId)break
    if(!demo)pastDialog(view)
  }
  if(valid()){
    view.loading=false
    pastDialog(view)
  }
}
function showRecord(start,heat){
  if(busy||modal.open)return
  const candidates=records().filter(r=>r.canMap&&r.start<=start).slice(0,12)
  if(!candidates.length||candidates[0].start!==start)return
  pastView={run:candidates[0],candidates,heat,maps:[],attempts:0,version:0,skipped:0}
  return loadPast(pastView)
}
function changeLayer(key){
  const view=pastView
  if(!view||!modal.open||!view.maps.length)return
  if(key==='route'){
    view.heat=false;view.version++;view.loading=false
    return pastDialog(view)
  }
  if(key!=='heat'&&key!=='more')return
  const wasHeat=view.heat
  view.heat=true
  if(wasHeat&&key==='heat')return
  if(!busy&&!view.loading&&view.maps[0].archiveId&&(view.attempts===1||key==='more'))return loadPast(view)
  pastDialog(view)
}
