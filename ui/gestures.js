'use strict'
// Mouse, WebKit and native gesture coordinates use window CSS pixels.
let drag=null, dragged=false, viewportFrame=0, cameraFrame=0, repaintPlan=false, pinch=null
let pivot=null
const clamp=(v,a,b)=>Math.max(a,Math.min(v,b))
const zoneSize=([x,y,r,b])=>`${num((r-x)/20,2)} × ${num((b-y)/20,2)} ${loc('м')}`
const artTransform=()=>`translate(${dx}px,${dy}px) scale(${zoom})${frame?.scene?'':` rotate(${angle}deg)`}`
function mapBounds(){
  if(modal.open || document.hidden || !demo&&!frame)return
  return $('#viewport')?.getBoundingClientRect()
}
// WKWebView may omit the CSS scale of #art from getScreenCTM(). Use
// the actual SVG bounds in clientX/Y coordinates. Fit the viewBox
// with xMidYMid meet and apply the floor matrix for grid rotation and tilt.
function mapToScreen(){
  const plane=$('#map-plane')
  if(!plane || plane.transform.baseVal.numberOfItems!==1)return null
  const svg=plane.ownerSVGElement, rect=svg.getBoundingClientRect(), view=svg.viewBox.baseVal
  const scale=Math.min(rect.width/view.width,rect.height/view.height)
  if(!(scale>0 && Number.isFinite(scale)))return null
  return new DOMMatrix()
    .translate(rect.left+rect.width/2,rect.top+rect.height/2)
    .scale(scale)
    .translate(-view.x-view.width/2,-view.y-view.height/2)
    .multiply(plane.transform.baseVal.getItem(0).matrix)
}
function syncViewport(){
  if(!bridge)return
  const box=mapBounds()
  const x=box?Math.max(0,box.left):0,y=box?Math.max(0,box.top):0
  const width=box?Math.max(0,Math.min(innerWidth,box.right)-x):0
  const height=box?Math.max(0,Math.min(innerHeight,box.bottom)-y):0
  bridge.postMessage({op:'viewport',x,y,width,height}).catch(()=>{})
}
function syncViewportSoon(){
  if(!viewportFrame)viewportFrame=requestAnimationFrame(()=>{viewportFrame=0;syncViewport()})
}
addEventListener('resize',syncViewportSoon)
document.addEventListener('scroll',syncViewportSoon,true)
document.addEventListener('visibilitychange',syncViewportSoon)
function paintMap(rebuild=false){
  repaintPlan ||= rebuild
  if(!cameraFrame)cameraFrame=requestAnimationFrame(renderCamera)
}
function renderCamera(){
  cameraFrame=0
  const art=$('#art')
  if(art && (demo||frame)){
    if(repaintPlan)art.innerHTML=mapArt()
    art.style.transform=artTransform()
    sizePins()
    const projection=pivot && pivot.frame===frame && mapToScreen()
    if(projection){
      const next=pivot.point.matrixTransform(projection)
      pan(dx+pivot.x-next.x,dy+pivot.y-next.y,$('#viewport').getBoundingClientRect())
      art.style.transform=artTransform()
    }
    centerRobot()
    $('[data-act="minus"]').disabled=zoom<=1
    $('[data-act="plus"]').disabled=zoom>=5
  }
  repaintPlan=false;pivot=null
}
function pan(x,y,bounds){
  const limit=zoom/2-.26
  dx=clamp(x,-bounds.width*limit,bounds.width*limit)
  dy=clamp(y,-bounds.height*limit,bounds.height*limit)
}
function moveMap({type,x,y,delta=0,dx:mx=0,dy:my=0}){
  const box=mapBounds()
  if(!box||drag||![delta,mx,my].every(Number.isFinite))return
  const cx=box.left+box.width/2,cy=box.top+box.height/2
  const atPointer=x!==undefined&&y!==undefined
  if(x===undefined&&y===undefined){x=cx;y=cy}
  if(!Number.isFinite(x)||!Number.isFinite(y)||x<box.left||x>box.right||y<box.top||y>box.bottom)return
  if(type==='zoom'){
    if(atPointer)stopFollowing()
    const next=clamp(zoom*Math.exp(delta),1,5), factor=next/zoom
    zoom=next
    pan((x-cx)*(1-factor)+dx*factor,(y-cy)*(1-factor)+dy*factor,box)
  }else if(type==='pan'){stopFollowing();pan(dx+mx,dy+my,box)}
  else if(type==='rotate'){
    const matrix=mapToScreen()
    if(atPointer && matrix && zoom>1 && !pivot && !cameraFrame)pivot={frame,x,y,point:new DOMPoint(x,y).matrixTransform(matrix.inverse())}
    angle=(angle+delta)%360
  }
  else return
  paintMap(type==='rotate'&&!!frame?.scene)
}
window.mapGesture=moveMap
// AppKit handles these events in the app. Browsers support the same gestures.
document.addEventListener('wheel',e=>{
  if(!mapBounds()||!e.target.closest('#viewport'))return
  e.preventDefault()
  const delta=-e.deltaY*(e.deltaMode===1 ? .06 : e.ctrlKey ? .012 : .002)
  moveMap({type:e.altKey?'rotate':'zoom',x:e.clientX,y:e.clientY,delta:e.altKey?delta*90:delta})
},{passive:false})
document.addEventListener('gesturestart',e=>{
  if(!mapBounds()||!e.target.closest('#viewport'))return
  e.preventDefault()
  pinch={scale:1,rotation:0}
},{passive:false})
document.addEventListener('gesturechange',e=>{
  if(!pinch)return
  e.preventDefault()
  if(e.scale>0)moveMap({type:'zoom',delta:Math.log(e.scale/pinch.scale),x:e.clientX,y:e.clientY})
  if(e.rotation!==pinch.rotation)moveMap({type:'rotate',delta:e.rotation-pinch.rotation})
  pinch={scale:e.scale||1,rotation:e.rotation||0}
},{passive:false})
document.addEventListener('gestureend',()=>{pinch=null})
document.addEventListener('dblclick',e=>{
  if(mapBounds()&&e.target.closest('#viewport')){resetZoom();paintMap(true)}
})

function abortDrag(){
  if(drag?.inverse)zone=drag.before
  drag=null;dragged=false;pinch=null
  $('#viewport')?.classList.remove('dragging')
  $('#ruler')?.remove()
}
function beginSelection(x,y){
  // Finish the last gesture before fixing coordinates for the whole selection.
  if(cameraFrame){cancelAnimationFrame(cameraFrame);renderCamera()}
  const matrix=mapToScreen()
  if(!matrix)return
  const inverse=matrix.inverse()
  if(![inverse.a,inverse.b,inverse.c,inverse.d,inverse.e,inverse.f].every(Number.isFinite))return
  const point=new DOMPoint(x,y).matrixTransform(inverse)
  const a=Math.round(point.x), b=Math.round(point.y)
  if(zone){
    const [left,top,right,bottom]=zone
    for(const cx of [left,right])for(const cy of [top,bottom]){
      const p=new DOMPoint(cx,cy).matrixTransform(matrix)
      if(Math.hypot(p.x-x,p.y-y)<=12)return {inverse,before:zone,a:cx===left?right:left,b:cy===top?bottom:top}
    }
    if(a>=left&&a<=right&&b>=top&&b<=bottom)return {inverse,before:zone,a,b,move:true}
  }
  // SVG margins lie outside the grid. Clamp only the end of the drag.
  if(a<0||a>frame.scene.width||b<0||b>frame.scene.height)return
  return {inverse,before:zone,a,b}
}
function selection(x,y){
  const {a,b,before}=drag
  const point=new DOMPoint(x,y).matrixTransform(drag.inverse)
  const r=clamp(Math.round(point.x),0,frame.scene.width)
  const t=clamp(Math.round(point.y),0,frame.scene.height)
  if(!drag.move){
    if(a===r||b===t)return null
    return [Math.min(a,r),Math.min(b,t),Math.max(a,r),Math.max(b,t)]
  }
  const [left,top,right,bottom]=before
  const vx=clamp(r-a,-left,frame.scene.width-right),vy=clamp(t-b,-top,frame.scene.height-bottom)
  return [left+vx,top+vy,right+vx,bottom+vy]
}
document.addEventListener('pointerdown',e=>{
  dragged=false
  if(!e.isPrimary||e.button!==0||!e.target.closest('#viewport')||!mapBounds()||busy&&busy!=='status')return
  const x=e.clientX,y=e.clientY
  const zoning=!editor&&scope==='zone'&&canZone()&&!e.altKey
  const start=zoning?beginSelection(x,y):null
  if(zoning&&!start)return say(loc('Начните выделять зону внутри карты.'))
  drag={x,y,dx,dy,pointer:e.pointerId,...start}
})
document.addEventListener('pointermove',e=>{
  const box=$('#viewport')
  if(!drag||!box||drag.pointer!==e.pointerId||!(e.buttons&1))return
  const x=e.clientX-drag.x, y=e.clientY-drag.y
  if(!dragged) {
    if(Math.abs(x)+Math.abs(y)<4)return
    box.setPointerCapture(e.pointerId)
    box.classList.add('dragging')
    stopFollowing()
    if(drag.inverse)box.insertAdjacentHTML('beforeend','<output id="ruler"></output>')
    dragged=true
  }
  if(drag.inverse){
    zone=selection(e.clientX,e.clientY)
    $('#ruler').textContent=zone?zoneSize(zone):loc('Потяните по диагонали')
  }else pan(drag.dx+x,drag.dy+y,box.getBoundingClientRect())
  paintMap(!!drag.inverse)
})
document.addEventListener('pointerup',e=>{
  if(!drag||drag.pointer!==e.pointerId)return
  const selected=dragged&&drag.inverse
  if(selected) {
    zone=selection(e.clientX,e.clientY)
    if(!zone||zone[2]-zone[0]<10||zone[3]-zone[1]<10) {
      zone=drag.before
      say(loc('Минимальный размер зоны — 50 × 50 см.')+(zone?` ${loc('Сохранено прежнее выделение.')}`:''),true)
    }else if(fixedZones.some(r=>r.every((value,i)=>value===zone[i]))){
      zone=drag.before
      say(loc('Две зоны совпадают. Измените выделение.'),true)
    }else if(note.textContent===loc('Две зоны совпадают. Измените выделение.')||
      note.textContent.startsWith(loc('Минимальный размер зоны — 50 × 50 см.')))say('')
    revision++
  }
  drag=null
  $('#viewport')?.classList.remove('dragging')
  $('#ruler')?.remove()
  if(selected){paintMap(true);updatePanel()}
  setTimeout(()=>{if(!drag)dragged=false},40)
})
function endPointer(){
  if(drag){abortDrag();paintMap(true)}
}
document.addEventListener('pointercancel',endPointer)
addEventListener('blur',endPointer)
addEventListener('resize',endPointer)
