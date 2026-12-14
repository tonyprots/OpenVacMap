'use strict'
const assert=require('node:assert/strict')
const {test}=require('node:test')
global.window={}
require('../ui/furniture.js')
const {drawFurniture}=window
const items=[
  {kind:'sofa',x:52,y:81,w:40,h:18,angle:0},
  {kind:'bed',x:88,y:38,w:34,h:42,angle:90},
  {kind:'table',x:120,y:73,w:38,h:30,angle:180},
  {kind:'desk',x:47,y:23,w:28,h:22,angle:270},
  {kind:'rug',x:47,y:92,w:42,h:30,angle:0}
]

test('Все пять предметов имеют отдельные миниатюры, локальные материалы и не перехватывают клики',()=>{
  for(const raised of [false,true]){
    const svg=drawFurniture(items,raised)
    assert.match(svg,/^<g pointer-events="none"/)
    assert.equal((svg.match(/<use /g)||[]).length,5)
    assert.doesNotMatch(svg,/<text|<image|<script|<foreignObject|data-room|NaN|undefined|Infinity|https?:/)
    const ids=[...svg.matchAll(/ id="([^"]+)"/g)].map(m=>m[1])
    assert.equal(new Set(ids).size,ids.length)
    assert.ok(ids.every(id=>id.startsWith('orb-fur-')))
    for(const [,id] of svg.matchAll(/(?:href="#|url\(#)([^")]+)/g))assert.ok(ids.includes(id),id)
    for(const id of ['grain','stitch','diamonds'])assert.ok(svg.includes('url(#orb-fur-'+id+')'))
    assert.match(svg,/<\/defs><g transform="translate\(47 92\)/)
  }
})

test('Размер меняется вокруг центра. Наклон торцов учитывает поворот камеры и самого предмета',()=>{
  for(const angle of [0,90,180,270])for(const camera of [-22,0,45,97,180]){
    const item={...items[0],x:53.25,y:62.5,w:50,h:27,angle}
    const flat=drawFurniture([item],false,camera)
    const raised=drawFurniture([item],true,camera)
    assert.notEqual(flat,raised)
    const place='translate(53.25 62.5) rotate('+angle+') scale(1.25 1.5) translate(-20 -9)'
    assert.ok(flat.includes(place)&&raised.includes(place))
    const top=raised.match(/translate\(([-.\d]+) ([-.\d]+)\)"><rect x="0" y="0" width="40" height="18" rx="2" fill="url\(#orb-fur-blue\)"/)
    assert.ok(top)
    const dx=Number(top[1])*1.25,dy=Number(top[2])*1.5
    const rad=(camera+22+angle)*Math.PI/180
    assert.ok(Math.abs(dx*Math.cos(rad)-dy*Math.sin(rad))<.005)
    assert.ok(dx*Math.sin(rad)+dy*Math.cos(rad)<-1.5)
  }
})

test('Некорректные элементы и координаты не попадают в разметку',()=>{
  const attack='"><script>bad()</script>'
  for(const field of ['kind','x','y','w','h','angle']){
    assert.equal(drawFurniture([{...items[0],[field]:attack}],true),'')
  }
  for(const invalid of [{kind:'__proto__'},{kind:'constructor'},{x:-1},{x:NaN},{y:1025},
    {h:0},{w:Infinity},{w:true},{angle:45},{angle:'90'}]){
    assert.equal(drawFurniture([items[1],{...items[0],...invalid}],false),'')
  }
  assert.equal(drawFurniture([{...items[0],text:attack,color:attack,node:attack}]),drawFurniture([items[0]]))
  for(const bad of [null,{},[],[null],Array(3),Array(33).fill(items[0])])assert.equal(drawFurniture(bad),'')
  assert.equal(drawFurniture(items,true,Infinity),'')
  assert.equal(drawFurniture(items,'3d'),'')
})

test('Для одинаковых предметов один шаблон, максимум 32 экземпляра',()=>{
  const svg=drawFurniture(Array(32).fill(items[2]),true)
  assert.equal(svg.match(/<use /g).length,32)
  assert.equal(svg.match(/id="orb-fur-model-/g).length,1)
  assert.ok(svg.length<20000)
})
