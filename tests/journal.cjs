'use strict'
const assert=require('node:assert/strict')
const {readFileSync}=require('node:fs')
const {test}=require('node:test')
const vm=require('node:vm')
const source=readFileSync(require.resolve('../ui/journal.js'),'utf8')
const J=vm.runInNewContext(source+'\nJournal',{atob})
const start=1700000000
const run=(fields={})=>({start,area:10,seconds:600,complete:true,...fields})
const stamp=(year,month,day,hour=12,minute=0)=>new Date(year,month-1,day,hour,minute).getTime()/1000
const samples=(...rates)=>rates.map((rate,i)=>run({start:start+i,seconds:10*rate}))
const scene=(width,height,cells)=>({width,height,cells:Buffer.from(cells).toString('base64')})

test('Календарь учитывает смену года и правила високосных столетий',()=>{
  const december=J.month(new Date(2023,11,31))
  const january=J.date(december+1)
  assert.deepEqual([january.getFullYear(),january.getMonth(),january.getDate(),january.getHours()],[2024,0,1,12])
  assert.equal(J.month(january),december+1)
  assert.equal(J.days(december),31)
  assert.equal(J.days(december+4),30)
  for(const [year,n] of [[2000,29],[2023,28],[2024,29],[2100,28]]){
    const feb=J.month(new Date(year,1,1))
    assert.equal(J.days(feb),n)
    assert.equal(J.date(feb,n).getDate(),n)
    assert.equal(J.day(J.date(feb+1))-J.day(J.date(feb,n)),1)
  }
})

test('Давность считается по местным датам, включая весенний и осенний перевод часов',()=>{
  for(const [m,d] of [[2,10],[2,31],[9,27],[10,3],[11,31]]){
    const midnight=new Date(2024,m,d)
    assert.equal(J.day(new Date(2024,m,d,23,59,59)),J.day(midnight))
    assert.equal(J.day(new Date(2024,m,d+1))-J.day(midnight),1)
  }
})

test('Месячный отчёт считает дни отдельно от уборок, не переносит запись через полночь',()=>{
  const feb=J.month(new Date(2024,1,1))
  const rows=J.merge([],[
    run({start:stamp(2024,1,31,23,59)}),
    run({start:stamp(2024,2,1,0),area:5,seconds:300}),
    run({start:stamp(2024,2,29,9),area:12.5,seconds:750}),
    run({start:stamp(2024,2,29,23,59),area:2,seconds:125,complete:false}),
    run({start:stamp(2024,3,1,0)}),
    run({start:stamp(2023,2,1)})])
  const report=J.period(rows,feb)
  assert.deepEqual([report.runs.length,report.area,report.seconds,report.finished,report.active],[3,19.5,1175,2,2])
  assert.deepEqual([report.byDay.length,report.byDay[0].length,report.byDay[1].length,report.byDay[28].length],[29,1,0,2])
  assert.equal(report.byDay[28][0].complete,false)
  const empty=J.period(rows,feb+2)
  assert.deepEqual([empty.runs.length,empty.area,empty.seconds,empty.finished,empty.active],[0,0,0,0,0])
  assert.ok(empty.byDay.every(day=>day.length===0))
})

test('Повторная страница обновляет запись по точному времени, повреждённый дубль её не затирает',()=>{
  const first=Object.freeze(run({canMap:false,extra:'private'}))
  const rows=J.merge([first,run({start:start+1})],[run({canMap:true,seconds:333}),run({seconds:-1})])
  assert.deepEqual(Array.from(rows,r=>r.start),[start+1,start])
  assert.deepEqual({...rows[1]},{start,seconds:333,area:10,complete:true,canMap:true})
  assert.equal(first.seconds,600)
  assert.equal(J.period(rows,J.month(new Date(start*1000))).runs.length,2)
})

test('Объединение оставляет 60 самых свежих уникальных дат и отбрасывает неверные значения',()=>{
  const source=Array.from({length:80},(_,i)=>run({start:start+i}))
  const result=J.merge(source,source.slice().reverse())
  assert.equal(result.length,60)
  assert.deepEqual(Array.from(result,r=>r.start),Array.from({length:60},(_,i)=>start+79-i))
  assert.equal(source[0].start,start)
  const invalid=[null,undefined,{},false,...[
    {start:946684799},{start:4102444801},{start:String(start)},{start:start+.1},{start:NaN},
    {seconds:-1},{seconds:604801},{seconds:null},{seconds:Infinity},{seconds:'2'},
    {area:'10'},{area:NaN},{area:null},{area:-.1},{area:100001},{complete:1},{complete:null}
  ].map(run)]
  assert.equal(J.merge([],invalid).length,0)
  const edges=J.merge([],[run({start:946684800,area:0,seconds:0,complete:false,canMap:1}),
    run({start:4102444800,area:100000,seconds:604800,canMap:true})])
  assert.deepEqual(Array.from(edges,r=>r.canMap),[true,false])
})

test('Темп требует трёх завершённых уборок от 5 м² и двух минут, медиана отсекает выбросы',()=>{
  const base=samples(60,70)
  assert.equal(J.pace([]),null)
  for(const r of [run({complete:false}),run({area:4.99}),run({seconds:119}),...samples(11.9,420.1)]){
    assert.equal(J.pace([...base,r]),null)
  }
  assert.equal(J.pace([run({area:5,seconds:120}),...samples(24,24)]),24)
  assert.equal(J.pace(samples(12,12,12)),12)
  assert.equal(J.pace(samples(420,420,420)),420)
  assert.equal(J.pace(samples(50,60,70,80)),65)
  assert.equal(J.pace(samples(12,55,60,65,420)),60)
  assert.equal(J.pace(samples(20,60,130)),null)
  assert.equal(J.pace(samples(30,60,120)),60)
})

test('Прогноз учитывает количество проходов, нижний предел в минуту и верхний в сутки',()=>{
  const history=samples(50,60,70)
  for(const passes of [1,2,3])assert.equal(J.estimate(history,12.5,passes),750*passes)
  assert.equal(J.estimate(history,.01,1),60)
  assert.equal(J.estimate(history,480,3),86400)
  assert.equal(J.estimate(history,480.1,3),null)
  assert.equal(J.estimate(history.slice(0,2),10,1),null)
  for(const area of [null,undefined,0,-1,'5',Infinity,NaN])assert.equal(J.estimate(history,area,1),null)
  for(const passes of [null,0,4,1.5,'1',true,NaN])assert.equal(J.estimate(history,5,passes),null)
})

test('Остаток времени доступен с минуты и 5%, исчезает при 100% и неправдоподобном прогнозе',()=>{
  assert.equal(J.remaining(60,5),1140)
  assert.equal(J.remaining(600,25),1800)
  assert.equal(J.remaining(600,99.9),60)
  assert.equal(J.remaining(86400,50),86400)
  for(const [elapsed,percent] of [[59,50],[60,4.99],[60,100],[60,101],[86401,50],[NaN,5],
    [Infinity,10],[60,Infinity],[60,null],[null,10],[60,'50'],['60',10]]){
    assert.equal(J.remaining(elapsed,percent),null)
  }
})

test('Сетка переворачивает строки, отличает стены от пола и не присваивает безымянный пол комнате',()=>{
  const map=scene(4,2,[143,143,7,0,135,135,1,255])
  const grid=J.grid(map)
  assert.deepEqual([...grid.raster],[16,16,-1,0,17,17,31,0])
  assert.deepEqual([grid.total,grid.sizes[16],grid.sizes[17]],[5,2,2])
  assert.equal(J.areaOf(map,'all'),5/400)
  assert.equal(J.areaOf(map,'rooms',[16,17]),4/400)
  assert.equal(J.areaOf(map,'rooms',[17]),2/400)
  assert.equal(J.areaOf(map,'rooms',[16,18]),null)
  assert.equal(J.areaOf(map,'rooms',[]),null)
  assert.equal(J.areaOf(map,'zone',[],[[0,0,4,1]]),2/400)
  assert.equal(J.areaOf(map,'zone',[],[[0,1,4,2]]),3/400)
  assert.equal(J.areaOf(map,'zone',[],[[0,0,2,1],[0,1,3,2]]),5/400)
  assert.equal(J.areaOf(map,'zone',[],[[2,0,4,1]]),0)
  assert.equal(J.areaOf(map,'other'),null)
})

test('Площадь считается в м² по ячейкам 5 × 5 см, данные сетки обновляются после смены плана',()=>{
  const map=scene(20,20,Array(400).fill(135))
  const first=J.grid(map)
  assert.equal(J.grid(map),first)
  assert.equal(J.areaOf(map,'rooms',[16]),1)
  map.cells=Buffer.from(Array(400).fill(143)).toString('base64')
  assert.notEqual(J.grid(map),first)
  assert.equal(J.areaOf(map,'rooms',[16]),null)
  assert.equal(J.areaOf(map,'rooms',[17]),1)
  map.width=40;map.height=10
  assert.equal(J.grid(map).w,40)
  assert.equal(J.grid(map).h,10)
})

test('Для прогноза нужны уникальные номера комнат и корректные списки зон',()=>{
  const map=scene(2,2,[7,135,135,143])
  for(const ids of [null,undefined,'16',{},[16,16],[16,17,16],[0],[-1],['16'],[16.5],[false],[null]]){
    assert.equal(J.areaOf(map,'rooms',ids),null)
  }
  for(const zones of [null,undefined,false,{},'1234',{length:1,0:[0,0,2,2]}]){
    assert.equal(J.areaOf(map,'zone',[],zones),null)
  }
  assert.equal(J.areaOf(map,'rooms',[16,17]),3/400)
})

test('Пустой или повреждённый план, выход за границы и пятая зона не дают оценки',()=>{
  const map=scene(2,2,[135,135,135,135])
  for(const bad of [null,undefined,{},scene(0,1,[]),scene(1,1,[255]),scene(2,1,[1,0]),scene(2,2,[135]),
    scene(1,1,[135,135]),{...map,width:1025},{...map,height:1.5},{...map,cells:'!!!!!!!!'}]){
    assert.equal(J.grid(bad),null)
    assert.equal(J.areaOf(bad,'all'),null)
  }
  const rects=[[0,0,1,1],[1,0,2,1],[0,1,1,2],[1,1,2,2]]
  assert.equal(J.areaOf(map,'zone',[],rects),4/400)
  assert.equal(J.areaOf(map,'zone',[],[...rects,rects[0]]),null)
  assert.equal(J.areaOf(map,'zone',[],[]),null)
  for(const bad of [null,{},[],[0,0,1],[-1,0,1,1],[0,0,1,3],[1,0,1,1],[0,1,1,0],[0,0,1.5,1],['0',0,1,1]]){
    assert.equal(J.areaOf(map,'zone',[],[rects[0],bad]),null)
  }
})

test('Для совмещения архивов должны совпасть отпечаток, этаж и обе стороны сетки',()=>{
  const base={archiveId:'abc0'.repeat(8),floor:0,scene:{width:20,height:30}}
  assert.equal(J.compatible(base,structuredClone(base)),true)
  for(const next of [null,{...base,floor:1},{...base,floor:null},{...base,archiveId:'a'.repeat(32)},
    {...base,scene:{width:21,height:30}},{...base,scene:{width:20,height:31}}]){
    assert.equal(J.compatible(base,next),false)
    assert.equal(J.compatible(next,base),false)
  }
  for(const archiveId of [null,undefined,'','a'.repeat(31),'g'.repeat(32),' '.repeat(32)]){
    const entry={...base,archiveId}
    assert.equal(J.compatible(entry,entry),false)
  }
})

test('Одинаковые отпечатки не заменяют подтверждение этажа и наличие обеих карт',()=>{
  const base={archiveId:'0011'.repeat(8),floor:62,scene:{width:20,height:30}}
  assert.equal(J.compatible(base,structuredClone(base)),true)
  for(const floor of [null,undefined,NaN,'0',false,-1,1.5,63,255]){
    const record={...base,floor}
    assert.equal(J.compatible(record,{...record}),false)
  }
  for(const scene of [null,undefined]){
    assert.equal(J.compatible(base,{...base,scene}),false)
    assert.equal(J.compatible({...base,scene},base),false)
  }
})
