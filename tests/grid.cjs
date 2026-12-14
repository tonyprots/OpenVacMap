'use strict'
const assert = require('node:assert/strict')
const { test } = require('node:test')
global.window = {}
global.loc = key => key
require('../ui/grid.js')
const { devicePlan, resizeMapPins } = window

const rooms = [{id:16,name:'Гостиная'}, {id:17,name:'Кухня'}, {id:19,name:'Прихожая'}]
const grid = (width,height,bytes) => ({width,height,cells:Buffer.from(bytes).toString('base64')})
const scene = grid(5,2,[135,135,255,1,7,143,143,255,1,7])

test('Первая строка снизу, 7 и 255 без номера комнаты. Выбираем только известные сегменты',()=>{
  const svg=devicePlan({scene,rooms,view:'2d',showLabels:false})
  assert.match(svg,/data-room="16"><path d="M0 1H2V2H0Z"/)
  assert.match(svg,/data-room="17"><path d="M0 0H2V1H0Z"/)
  assert.match(svg,/data-unassigned="1"><path d="M2 0H3V2H2Z"/)
  assert.match(svg,/data-unassigned="1"><path d="M4 0H5V2H4Z"/)
  assert.deepEqual([...svg.matchAll(/data-room="(\d+)"/g)].map(m=>Number(m[1])).sort(),[16,17])
  const partial=devicePlan({scene,rooms:rooms.slice(1)})
  assert.doesNotMatch(partial,/data-room="16"/)
  assert.match(partial,/data-unassigned="1"><path d="M0 1H2V2H0Z"/)
  assert.match(partial,/data-room="17"/)
  assert.doesNotMatch(svg,/<text|Пылесос|База/)
  assert.notEqual(svg,devicePlan({scene,rooms,view:'3d',showLabels:false}))
})

const raster=(w,h,cell)=>grid(w,h,Array.from({length:w*h},(_,i)=>cell(i%w,h-1-Math.floor(i/w))))
const plane=svg=>svg.match(/<g id="map-plane" transform="matrix\(([^)]+)\)">/)[1].split(' ').map(Number)

const pins=svg=>[...svg.matchAll(/<g data-pin="(robot|dock)" transform="translate\(([^)]+)\)"><g data-pin-unit="([^"]+)" transform="scale\(([^)]+)\)"/g)]
  .map(([,kind,xy,u,scale])=>({kind,xy:xy.split(' ').map(Number),unit:Number(u),scale:Number(scale)}))

test('Центры меток совпадают с проекцией карты, а размер компенсирует зум в 2D и 3D',()=>{
  const scene={...raster(220,145,()=>135),bot:[32.4,86.8],dock:[195,25]}
  for(const view of ['2d','3d'])for(const angle of [0,37,-90,165]){
    let last=0
    for(const zoom of [1,1.25,2,3,4,5]){
      const svg=devicePlan({scene,rooms,view,angle,zoom})
      const [a,b,c,d]=plane(svg)
      const markers=pins(svg)
      assert.deepEqual(markers.map(p=>p.kind),['dock','robot'])
      for(const pin of markers){
        const [x,y]=pin.kind==='robot'?scene.bot:scene.dock
        assert.ok(Math.abs(pin.xy[0]-a*x-c*y)<.0001)
        assert.ok(Math.abs(pin.xy[1]-b*x-d*y)<.0001)
      }
      const {scale,unit}=markers[1]
      const diameter=24*scale*zoom/unit
      assert.ok(diameter>last)
      if(zoom===1)assert.ok(diameter>=21.99&&diameter<=26.01)
      if(zoom===5)assert.ok(diameter>=33.99&&diameter<=38.01)
      last=diameter
      assert.equal(markers[0].scale,scale)
    }
  }
  assert.ok(Math.abs(pins(devicePlan({scene}))[1].scale*24-7)<.0001)
  const atDock=devicePlan({scene:{...scene,bot:scene.dock}})
  assert.deepEqual(pins(atDock).map(p=>p.xy),[scene.dock,scene.dock])
  assert.match(atDock,/Пылесос у базы/)
  assert.doesNotMatch(devicePlan({scene:{...scene,bot:null}}),/data-pin="robot"/)
  assert.equal(devicePlan({scene,zoom:'" onload="bad'}),devicePlan({scene}))
})

test('Изменение масштаба затрагивает только внутренние группы, не меняет сдвиг и учитывает размеры SVG',()=>{
  const scene={...raster(300,200,()=>135),bot:[70,60],dock:[50,30]}
  const markup=devicePlan({scene,view:'3d',angle:27})
  const [, ,width,height]=markup.match(/viewBox="([^"]+)"/)[1].split(' ').map(Number)
  let writes=0
  const nodes=pins(markup).map(({unit,scale})=>({
    unit,transform:'scale('+scale+')',
    getAttribute(key){return key==='data-pin-unit'?String(unit):this[key]},
    setAttribute(key,value){assert.equal(key,'transform');this[key]=value;writes++}
  }))
  const svg={clientWidth:819,clientHeight:592,viewBox:{baseVal:{width,height}},
    querySelectorAll(selector){return selector==='[data-pin] > [data-pin-unit]'?nodes:[]}}
  for(const zoom of [1,5,2,5,1]){
    resizeMapPins(svg,zoom)
    const before=writes
    resizeMapPins(svg,zoom)
    assert.equal(writes,before)
    for(const node of nodes){
      const scale=Number(node.transform.match(/^scale\(([^)]+)\)$/)[1])
      const diameter=24*scale*zoom*Math.min(svg.clientWidth/width,svg.clientHeight/height)
      assert.ok(Math.abs(diameter-(22+12*Math.log(zoom)/Math.log(5)))<1e-6)
    }
  }
  svg.clientWidth=svg.clientHeight=0
  resizeMapPins(svg,5)
  assert.equal(nodes[1].transform,'scale('+pins(devicePlan({scene,view:'3d',angle:27,zoom:5}))[1].scale+')')
  assert.doesNotThrow(()=>resizeMapPins(null,1))
})

test('Открытая сетка без сегмента, неизвестное препятствие и обе разновидности стен различаются',()=>{
  const scene=grid(9,1,[0,1,9,8,2,255,7,135,247])
  const svg=devicePlan({scene,rooms,showLabels:false})
  const selectable=[...svg.matchAll(/data-(room|unassigned)="(\d+)"><path d="M(\d+) /g)]
  assert.deepEqual(selectable.map(([,kind,id,x])=>[kind,+id,+x]),[
    ['unassigned',1,5],['unassigned',1,6],['room',16,7],['unassigned',1,8]
  ])
  assert.equal((svg.match(/id="map-plane"/g)||[]).length,1)
  assert.deepEqual(plane(svg),[1,0,0,1,0,0])
})

test('Экструзия идёт только по связанному контуру стены, без отдельных пикселей лидара',()=>{
  const single=raster(100,60,(x,y)=>x===55&&y===12?1:135)
  assert.doesNotMatch(devicePlan({scene:single,view:'3d'}),/map-facades/)
  const scene=raster(100,60,(x,y)=>{
    if(x<4||x>95||y<5||y>54)return 0
    if(x===4||x===95||y===5||y===54)return 1
    if(x===55&&y===12||x===80&&y===40||x===6&&y===28)return 9
    return 135
  })
  const svg=devicePlan({scene,view:'3d',rooms})
  const sides=svg.match(/<g class="map-facades"[^>]+>(.*?)<\/g>/)[1]
  assert.equal((sides.match(/M/g)||[]).length,4)
  assert.ok(new Set([...sides.matchAll(/fill="(#[0-9a-f]{6})"/g)].map(m=>m[1])).size>=2)
  assert.doesNotMatch(devicePlan({scene,view:'2d'}),/map-facades/)
})

test('Проекция вращается по часовой стрелке и допускает обратный перевод зоны для 2D и 3D',()=>{
  const scene=raster(90,60,(x,y)=>x<44?135:143)
  const zone=[3,9,71,55]
  assert.deepEqual(plane(devicePlan({scene,angle:90})),[0,1,-1,0,0,0])
  for(const view of ['2d','3d'])for(const angle of [0,30,90,-147,180,270,360]){
    const svg=devicePlan({scene,view,angle,rooms,zone,zoning:true})
    assert.doesNotMatch(svg,/<text|class="plan-tint"/)
    assert.match(svg,/class="map-zone"><path d="M3 9L71 9L71 55L3 55Z"/)
    const [a,b,c,d,tx,ty]=plane(svg),det=a*d-b*c
    assert.ok(det>.6)
    const [l,t,w,h]=svg.match(/viewBox="([^"]+)"/)[1].split(' ').map(Number)
    for(const [x,y] of [[0,0],[90,60],[90,0],[0,60],[3,9],[71,55]]){
      const px=a*x+c*y+tx,py=b*x+d*y+ty
      assert.ok(px>=l&&px<=l+w&&py>=t&&py<=t+h)
      assert.ok(Math.abs((d*(px-tx)-c*(py-ty))/det-x)<1e-6)
      assert.ok(Math.abs((a*(py-ty)-b*(px-tx))/det-y)<1e-6)
    }
  }
})

test('Зона, стены и ограничения остаются видимыми при скрытии подписей и маршрута',()=>{
  const example={...scene,bot:[1,1],dock:[1,1],walls:[[[0,0],[2,1]]],
    forbidden:[[[1,1],[2,1],[2,2],[1,2]]],dry:[[[3,0],[4,0],[4,1],[3,1]]]}
  const svg=devicePlan({scene:example,rooms,view:'3d',zone:[0,0,5,2],zoning:true,showPath:false})
  assert.doesNotMatch(svg,/<text/)
  assert.match(svg,/M0 0L5 0L5 2L0 2Z/)
  assert.match(svg,/M1 1L2 1L2 2L1 2Z/)
  assert.match(svg,/M3 0L4 0L4 1L3 1Z/)
  assert.match(svg,/M0 0L2 1/)
  assert.ok(svg.indexOf('map-limits')>svg.indexOf('map-zone')&&svg.indexOf('map-limits')>svg.indexOf('Пылесос'))
})

test('Ковёр повторяет нижнюю строку V1, границы стен и неполные байты маски',()=>{
  const frame={...grid(5,2,[135,1,135,135,135,135,135,135,135,135]),carpet:btoa(String.fromCharCode(7,3))}
  assert.match(devicePlan({scene:frame}),/d="M3 0h2v1H3ZM0 1h1v1H0ZM2 1h1v1H2Z" fill="url\(#live-fabric\)"/)
  assert.doesNotMatch(devicePlan({scene:frame,showCarpet:false}),/data-carpet=/)
  frame.carpet='!!!!'
  assert.match(devicePlan({scene:frame}),/id="map-plane"/)
  assert.doesNotMatch(devicePlan({scene:frame}),/data-carpet=/)
})

test('Кэш учитывает замену данных, подписи и выбор меняются без повторной расшифровки',()=>{
  const scene=raster(110,90,(x,y)=>x<50?135:x<60?159:143)
  const original=global.atob
  let calls=0
  global.atob=value=>{calls++;return original(value)}
  try{
    const plain=devicePlan({scene,rooms})
    assert.match(plain,/Прихожая/)
    for(const angle of [0,17,90,183,366]){
      const chosen=devicePlan({scene,rooms,selected:[19],view:'3d',angle})
      assert.match(chosen,/data-room="19"><path[^>]+stroke="#155acb"/)
      assert.match(chosen,/Прихожая/)
      assert.doesNotMatch(chosen,/NaN|Infinity|undefined/)
    }
    assert.equal(calls,1)
    scene.cells=grid(110,90,Array(9900).fill(255)).cells
    assert.doesNotMatch(devicePlan({scene,rooms}),/data-room=/)
    assert.equal(calls,2)
  }finally{global.atob=original}
})

test('Учитываем координаты и не соединяем разные отрезки маршрута',()=>{
  const demo = {...scene, paths:[[[1,1],[3,1]],[[2,0],[4,1]]],bot:[1,1],dock:[3,0],walls:[[[0,0],[1,1]]],
    forbidden:[[[1,1],[2,1],[2,2],[1,2]]],dry:[[[3,0],[4,0],[4,1],[3,1]]]}
  const svg=devicePlan({scene:demo,rooms,selected:[16]})
  assert.match(svg,/M1 1L3 1M2 0L4 1/)
  assert.match(svg,/M1 1L2 1L2 2L1 2Z/)
  assert.match(svg,/M3 0L4 0L4 1L3 1Z/)
  assert.match(svg,/M0 0L1 1/)
  assert.match(svg,/Пылесос/)
  assert.match(svg,/База/)
  const hidden=devicePlan({scene:demo,rooms,showPath:false})
  assert.doesNotMatch(hidden,/M1 1L3 1M2 0L4 1/)
  assert.match(hidden,/M1 1L2 1L2 2L1 2Z/)
})

test('Имена комнат не становятся разметкой, управляющие символы не меняют направление текста',()=>{
  const svg=devicePlan({scene:grid(1,1,[135]),rooms:[{id:16,name:'\u202e</text><script>alert("тест")</script>&\u0000'}]})
  assert.match(svg,/&lt;\/text&gt;&lt;script&gt;alert\(&quot;тест&quot;\)&lt;\/script&gt;&amp;/)
  assert.doesNotMatch(svg,/<script|\u202e|\u0000/)
  const invalid=devicePlan({scene,rooms:[{id:'16" onload="alert(1)',name:'Еще'}]})
  assert.doesNotMatch(invalid,/onload|data-room=/)
})

test('При повреждении, неоднозначности или чрезмерной сложности отдаём управление резервному PNG',()=>{
  for (const bad of [null, {}, {...scene,width:0},{...scene,height:1025},{...scene,cells:'bad!'},
      {...scene,paths:[[['" onload="',1]]]},{...scene,bot:[Infinity,1]},
      {...scene,walls:[[[1,1],[3,NaN]]]},{...scene,dry:[[[1,1]]]},
      {...scene,paths:[Array(12001).fill([0,0])]},
      grid(256,256,Array.from({length:65536},(_,i)=>(i+Math.floor(i/256))%2 ? 135 : 143))]) {
    assert.equal(devicePlan({scene:bad,rooms}),'')
  }
  assert.equal(devicePlan({scene,rooms:[rooms[0],rooms[0]]}),'')
  assert.equal(devicePlan({scene,angle:Infinity}),'')
  assert.equal(devicePlan({scene,zone:[0,0,4,'5" onload="bad']}),'')
})
