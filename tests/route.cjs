'use strict'
const assert=require('node:assert/strict'),
  {readFileSync}=require('node:fs'),
  {test}=require('node:test'),
  {runInNewContext}=require('node:vm'),
  grid=readFileSync(require.resolve('../ui/grid.js'),'utf8'),
  tracking=readFileSync(require.resolve('../ui/tracking.js'),'utf8'),
  path=[[[2,4],[3,5]],[[3,5],[6,9],[7,11]]],
  nextPath=[[[2,4],[3,5]],[[3,5],[6,8],[7,11]]]

function setup(){
  const robot={floor:0,layoutId:'flat',mapId:'a',png:'iVBORw0KGgoA',
    scene:{paths:path,bot:[7,11],dock:[7,10],cells:'floor'}},
    app={
      loc:key=>key, live:true,stale:false,editor:null,drag:null,busy:'',epoch:1,zone:null,tab:'map',showPath:true,
      state:{state:'charging',seconds:1200,area:15,floor:0},frame:structuredClone(robot),
      frameTime:0,lastMapTry:0,mapError:'',autoMap:true,view:'2d',
      addEventListener(){},draw(){},now:Date.now,matchMedia:()=>({matches:true}),
      document:{hidden:false},modal:{open:false},hideFinished:false,
      receipts:[],bridge:{postMessage:async request=>{app.receipts.push(request);return {ok:true}}},
      call:async op=>{
        assert.equal(op,'map')
        return structuredClone(robot)
      }
    }
  app.window=app
  runInNewContext(grid,app)
  runInNewContext(readFileSync(require.resolve('../ui/zones.js'),'utf8'),app)
  runInNewContext(tracking,app)
  function status(change){
    Object.assign(app.state,change)
    app.observeRouteStatus(app.state)
  }
  async function refresh(paths,background=false){
    robot.scene.paths=paths
    app.lastMapTry=0
    await app.getMap(background)
    return app.frame.scene.paths
  }
  return {app,robot,status,refresh}
}

test('Один просмотр не прерывается сменой вида и свежими снимками. Возврат на вкладку скрывает маршрут',async()=>{
  const {app,robot,status,refresh}=setup()
  robot.routeSeen=false
  await refresh(path)
  app.trackDisplayedRoute()
  app.view='3d'
  app.trackDisplayedRoute()
  assert.ok(app.routeVisible())
  assert.equal(app.receipts.length,1)
  assert.deepEqual({...app.receipts[0]},{op:'routeViewed',mapId:'a'})
  robot.routeSeen=true
  robot.mapId='b'
  await refresh(path,true)
  app.trackDisplayedRoute()
  assert.ok(app.routeVisible())
  app.tab='shield'
  app.trackDisplayedRoute()
  app.tab='map'
  app.trackDisplayedRoute()
  assert.ok(!app.routeVisible())
  assert.equal(app.receipts.length,1)
  status({state:'cleaning',seconds:0,area:0})
  assert.ok(app.routeVisible())
  robot.routeSeen=false
  await refresh(nextPath,true)
  app.trackDisplayedRoute()
  assert.equal(app.receipts.length,1)
  status({state:'charging',seconds:1300,area:12})
  app.trackDisplayedRoute()
  assert.ok(app.routeVisible())
  assert.equal(app.receipts.length,2)
})

test('После перезапуска скрывается только отмеченный маршрут. Смена слоя не отменяет отметку',async()=>{
  const {app,robot,refresh}=setup()
  robot.routeSeen=true
  await refresh(path)
  app.trackDisplayedRoute()
  assert.ok(!app.routeVisible())
  app.showPath=false
  app.trackDisplayedRoute()
  app.showPath=true
  assert.ok(!app.routeVisible())
  assert.equal(app.receipts.length,0)
  robot.routeSeen=false
  await refresh(nextPath)
  app.trackDisplayedRoute()
  assert.ok(app.routeVisible())
  assert.equal(app.receipts.length,1)
})

test('Фоновая загрузка, выключенный слой и настройка немедленного скрытия не расходуют первый просмотр',()=>{
  const {app}=setup()
  app.frame.routeSeen=false
  for(const [object,key,value] of [
    [app,'showPath',false],[app,'hideFinished',true],[app,'tab','care'],
    [app.document,'hidden',true],[app.modal,'open',true],[app,'editor',{}],[app,'stale',true]
  ]){
    const old=object[key]
    object[key]=value
    app.trackDisplayedRoute()
    object[key]=old
    assert.ok(app.routeVisible())
    assert.equal(app.receipts.length,0)
  }
  app.trackDisplayedRoute()
  assert.equal(app.receipts.length,1)
})

test('Очистка касается только линии. Смена токена, уточнение конца и повтор после старта её не возвращают',async()=>{
  const {app,robot,status,refresh}=setup()
  assert.ok(app.canClearRoute())
  assert.ok(app.clearRoute())
  assert.equal(app.frame.scene.paths.length,0)
  assert.ok(!app.canClearRoute(true))
  assert.deepEqual({...app.frame,scene:{...app.frame.scene,paths:path}},robot)
  robot.mapId='b'
  assert.equal((await refresh(path)).length,0)
  assert.equal(app.frame.mapId,'b')
  const shorter=[path[0]],longer=[...path,[[7,11],[7,10]]]
  assert.equal((await refresh(shorter,true)).length,0)
  assert.equal((await refresh(longer)).length,0)
  status({state:'cleaning',seconds:0,area:0})
  assert.equal((await refresh(longer,true)).length,0)
  assert.equal((await refresh(path,true)).length,0)
  assert.deepEqual(await refresh(nextPath,true),nextPath)
})

test('Если Mac пропустил уборку, обновлённые показатели позволяют показать новый маршрут',async()=>{
  const {app,status,refresh}=setup()
  app.clearRoute()
  status({state:'idle',seconds:0,area:0})
  assert.equal((await refresh([path[0]])).length,0)
  status({state:'charging',seconds:320,area:4})
  assert.deepEqual(await refresh(nextPath),nextPath)
})

test('Скрытые линии разделены по этажам и планам и забываются при закрытии сеанса',async()=>{
  const {app,robot,status,refresh}=setup()
  app.clearRoute()
  status({floor:1})
  robot.floor=1
  assert.deepEqual(await refresh(path),path)
  app.clearRoute()
  status({floor:0})
  robot.floor=0
  robot.layoutId='new'
  assert.deepEqual(await refresh(path),path)
  robot.layoutId='flat'
  assert.equal((await refresh(path)).length,0)
  app.resetTracking()
  assert.deepEqual(await refresh(path),path)
})

test('Фильтр не подменяет повреждённый или чрезмерно длинный путь валидной пустой линией',async()=>{
  const {app,refresh}=setup()
  app.clearRoute()
  for(const broken of [[[[3,4],null]],[Array(12001).fill([0,0])]]){
    assert.deepEqual(await refresh(broken),broken)
    assert.ok(!app.canClearRoute(true))
  }
  assert.equal((await refresh(path)).length,0)
})

test('Очистка доступна только на интерактивном плане в покое. Можно убрать и выключенный слой',()=>{
  const {app,status}=setup()
  for(const state of ['cleaning','returning','paused','offline','error','other']){
    status({state})
    assert.ok(!app.clearRoute())
  }
  status({state:'idle',floor:null})
  assert.ok(!app.clearRoute())
  status({floor:1})
  assert.ok(!app.clearRoute())
  status({floor:0})
  app.stale=true
  assert.ok(!app.clearRoute())
  app.stale=false
  app.showPath=false
  assert.ok(!app.canClearRoute())
  assert.ok(app.canClearRoute(true))
  assert.ok(app.clearRoute())
  assert.equal(app.showPath,false)
  app.frame.scene.paths=[[[1,2]]]
  assert.ok(!app.canClearRoute(true))
  app.frame.scene=null
  assert.ok(!app.clearRoute())
})
