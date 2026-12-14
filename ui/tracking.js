'use strict'
// Animate only the new part of the route, with both endpoints confirmed.
// Jump to the new position if the track breaks or the grid dimensions change.
function followTrace(previous,current){
  if(matchMedia('(prefers-reduced-motion: reduce)').matches||!routeVisible()||!previous?.bot||!current?.bot||
      previous.width!==current.width||previous.height!==current.height||
      !previous.paths?.length||current.paths?.length!==previous.paths.length)return
  const pin=$('#art [data-pin="robot"]'), plane=$('#map-plane')
  if(!pin||!plane)return
  const old=previous.paths.at(-1), part=current.paths.at(-1)
  const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1])
  if(!old.length||part.length<=old.length||part.length-old.length>256||
     distance(old.at(-1),previous.bot)>2||distance(part.at(-1),current.bot)>2||
     !old.every((p,i)=>distance(p,part[i])<.01))return
  const matrix=plane.transform.baseVal.getItem(0).matrix
  const points=[previous.bot,...part.slice(old.length),current.bot]
  const lengths=[0]
  for(let i=1;i<points.length;i++){
    const step=distance(points[i-1],points[i])
    if(step>20)return
    lengths.push(lengths[i-1]+step)
  }
  const total=lengths.at(-1)
  if(total<.1)return
  const began=performance.now(), duration=Math.min(1700,360+total*16)
  const end=pin.getAttribute('transform')
  function tick(time){
    if(!pin.isConnected)return
    const t=Math.max(0,(time-began)/duration)
    if(t>=1||drag||document.hidden){pin.setAttribute('transform',end);return}
    const d=t*total
    const i=lengths.findIndex(n=>n>d)
    if(i<1){pin.setAttribute('transform',end);return}
    const p=points[i-1], q=points[i], f=(d-lengths[i-1])/(lengths[i]-lengths[i-1])
    const pos=new DOMPoint(p[0]+(q[0]-p[0])*f,p[1]+(q[1]-p[1])*f).matrixTransform(matrix)
    pin.setAttribute('transform','translate('+pos.x+' '+pos.y+')')
    requestAnimationFrame(tick)
  }
  tick(began)
}

function sizePins(){
  if(frame?.scene)window.resizeMapPins($('#art>svg'),zoom)
}
addEventListener('resize',sizePins)

// Follow the actual position on the map. Manual panning turns off tracking
// so the next frame cannot override the user's view.
let following=false
function stopFollowing(){
  if(!following)return
  following=false
  $('[data-act="follow"]')?.setAttribute('aria-pressed','false')
}
function centerRobot(){
  const box=$('#viewport')?.getBoundingClientRect(), art=$('#art')
  if(!following||!box||!frame?.scene?.bot||!art)return
  const projection=mapToScreen()
  if(!projection)return
  const position=new DOMPoint(...frame.scene.bot).matrixTransform(projection)
  pan(dx+box.left+box.width/2-position.x,dy+box.top+box.height/2-position.y,box)
  art.style.transform=artTransform()
}

// Roborock may refine the last point after docking and send the previous map
// when the next run begins. Until sign-out, keep only counters and fingerprints
// of the first and last hidden routes for each floor.
const clearedRoutes=new Map()
const viewedRoutes=new Map(),routeIds=new WeakMap(),sentReceipts=new WeakSet()
let visibleVisit=null
// Leave malformed data to the normal map checks and PNG fallback.
const hasRoute=paths=>window.validMapPaths(paths)&&paths.some(part=>part.length>1)
function routeStamp(paths){
  // Use FNV-1a only to compare routes on screen.
  const points=JSON.stringify(paths)
  let hash=2166136261
  for(const char of points)hash=Math.imul(hash^char.charCodeAt(0),16777619)
  return points.length+':'+hash
}
// This fingerprint stays in window memory. The driver computes the persistent
// marker and only tells the page whether the route has already been shown.
function viewId(){
  if(!frame?.scene?.paths?.length)return null
  if(routeIds.has(frame))return routeIds.get(frame)
  if(!hasRoute(frame.scene.paths))return null
  const id=JSON.stringify([frame.floor,frame.layoutId,routeStamp(frame.scene.paths)])
  routeIds.set(frame,id)
  return id
}
function routeVisible(){
  return showPath&&!routeViewedBefore()&&!(live&&hideFinished&&['idle','charging'].includes(state.state))
}
function routeViewedBefore(){
  if(!live||!frame||!['idle','charging'].includes(state.state))return false
  const id=viewId()
  return !!id&&visibleVisit!==id&&(frame.routeSeen===true||viewedRoutes.get(frame.floor)===id)
}
function trackDisplayedRoute(){
  if(tab!=='map'){visibleVisit=null;return}
  if(!live||document.hidden||modal.open||!canClearRoute())return
  const id=viewId()
  visibleVisit=id
  viewedRoutes.set(frame.floor,id)
  persistRouteView()
}
function persistRouteView(){
  if(frame.routeSeen!==false||sentReceipts.has(frame)||!frame.mapId||!bridge)return
  const current=frame
  sentReceipts.add(current)
  bridge.postMessage({op:'routeViewed',mapId:current.mapId}).then(reply=>{
    if(!reply?.ok)sentReceipts.delete(current)
  }).catch(()=>{sentReceipts.delete(current)})
}
function canClearRoute(includeHidden=false){
  return live&&!editor&&!stale&&!state.direct&&Number.isInteger(state.floor)&&frame?.floor===state.floor&&
    (state.state==='idle'||state.state==='charging')&&(includeHidden||routeVisible())&&hasRoute(frame.scene?.paths)
}
function clearRoute(){
  if(!canClearRoute(true))return false
  persistRouteView()
  retireRoute()
  return true
}
function retireRoute(){
  const first=routeStamp(frame.scene.paths)
  clearedRoutes.set(frame.floor,{layoutId:frame.layoutId,seconds:state.seconds,area:state.area,
    first,latest:first,started:false})
  frame.scene.paths=[]
}
function observeRouteStatus(update){
  if(['cleaning','paused'].includes(update.state)){
    viewedRoutes.delete(update.floor)
    visibleVisit=null
  }
  const hidden=clearedRoutes.get(update.floor)
  if(!hidden)return
  // The app may miss a start while the Mac sleeps. A counter reset to zero
  // alone cannot confirm a new cleaning run.
  hidden.started ||= update.state==='cleaning'||update.state==='paused'||
    update.seconds>0&&update.seconds!==hidden.seconds||update.area>0&&update.area!==hidden.area
}
function filterRoute(next){
  const hidden=clearedRoutes.get(next.floor),paths=next.scene?.paths
  if(!hidden||hidden.layoutId!==next.layoutId||!hasRoute(paths))return
  const stamp=routeStamp(paths)
  if(!hidden.started)hidden.latest=stamp
  else if(stamp!==hidden.first&&stamp!==hidden.latest){
    clearedRoutes.delete(next.floor)
    return
  }
  next.scene.paths=[]
}

let mapFlight=null, mapWanted=false, refreshAt=0, mapFailures=0
function resetTracking(){
  clearedRoutes.clear()
  viewedRoutes.clear()
  visibleVisit=null
  following=false
  autoMap=true
  mapWanted=false
  mapFlight=null
  refreshAt=0
  mapFailures=0
}
function mapDue(){
  if(editor||!autoMap||!mapWanted||state.hardware?.map===false||state.direct||state.floor===null||stale||tab!=='map'||
      modal.open||document.hidden||busy||drag||zone||fixedZones.length||now()-lastMapTry<10000)return false
  if(refreshAt)return now()>=refreshAt
  return ['cleaning','returning','target','manual'].includes(state.state)&&now()-lastMapTry>=15000
}
function queueMap(){
  if(autoMap&&mapWanted)refreshAt=Math.max(now(),lastMapTry+10000)
}
function getMap(background=false){
  if(editor||!live||busy||mapFlight||state.hardware?.map===false||state.direct||state.floor===null||drag)return
  // The driver limits map request frequency. A repeat click during this interval
  // must preserve the current selection and avoid a spurious connection error.
  if(lastMapTry&&now()-lastMapTry<8200){
    if(!frame?.mapId)queueMap()
    if(!background)say(frame?.mapId?loc('Карта только что обновилась.'):loc('Скоро можно будет обновить карту.'))
    return
  }
  const token=epoch
  mapWanted=true
  lastMapTry=now()
  refreshAt=0
  const pending=call('map')
  if(!frame)draw()
  mapFlight=pending.then(response=>{
    if(!live||epoch!==token)return
    const previous=frame
    if(response&&response.floor===state.floor&&typeof response.png==='string'&&
       response.png.length<11000000&&/^iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(response.png)){
      refreshZones(previous,response)
      filterRoute(response)
      frame=response;frameTime=now();mapError=''
      lastMapTry=frameTime;mapFailures=0
      if(!frame.scene)view='2d'
      if(!frame.scene?.bot)stopFollowing()
      if(tab==='map'){
        draw()
        if(background&&previous?.floor===frame.floor&&previous?.scene?.cells===frame.scene?.cells)
          followTrace(previous.scene,frame.scene)
      }
    }else{
      // Keep the timestamped image. Its data cannot authorize a zone cleaning.
      if(frame)frame.mapId=null
      refreshZones(previous,null)
      mapFailures++
      const retry=autoMap&&(mapFailures<4||['cleaning','returning'].includes(state.state))
      if(retry)refreshAt=now()+Math.min(120000,15000*2**Math.min(3,mapFailures-1))
      mapError=retry?loc('Карта задерживается. Повторю запрос автоматически.'):
        frame?loc('Не удалось обновить карту. Остался предыдущий план.'):loc('Не удалось получить карту Roborock.')
      if(tab==='map')draw()
    }
  }).finally(()=>{if(token===epoch)mapFlight=null})
  return mapFlight
}
