'use strict'
// All data is fictional. The simulator has no reference to the native bridge.
function createDemo() {
  const rooms = [
    {id:16,name:loc('Гостиная'),size:24,symbol:'sofa'},
    {id:17,name:loc('Кухня'),size:13,symbol:'cup'},
    {id:18,name:loc('Спальня'),size:17,symbol:'bed'},
    {id:19,name:loc('Прихожая'),size:9,symbol:'room'},
    {id:20,name:loc('Ванная'),size:6,symbol:'bath'}
  ]
  const runs = [[17],[16],[18],[19],[16,17],[20],[],[18],[16,17,18],[16,19]].map((ids,i) => {
    const area=ids.length?rooms.reduce((sum,r)=>sum+(ids.includes(r.id)?r.size:0),0):57
    const d = new Date(Date.now()-7200000)
    d.setDate(d.getDate()-[0,1,3,5,8,10,12,16,19,24][i])
    if(i)d.setHours(i%2?16:10, i*5, 0, 0)
    else d.setSeconds(0,0)
    return {start:d.getTime()/1000, rooms:ids, canMap:true, area, seconds:Math.round(area*66+i*29),complete:i!==4}
  })
  const care = {brush:196,side:82,filter:38,sensor:9,count:184,area:7825,seconds:526260}
  const status = {title:'Roborock S8',model:'roborock.vacuum.a51',state:'cleaning',battery:76,floor:0,rooms,fan:102,water:202,area:32.4,seconds:2232,progress:0.57,itinerary:[]}
  let previous = Date.now(), duration = 3920, target = 57, remaining = 0
  function end(complete) {
    if (['cleaning','paused'].includes(status.state)) {
      runs.unshift({start: Math.floor(Date.now()/1000-status.seconds), area:status.area, seconds:status.seconds, complete,rooms:status.itinerary.slice(),canMap:complete})
      runs.length = Math.min(10, runs.length)
      care.count++; care.area += status.area; care.seconds += status.seconds
    }
  }
  function update() {
    const now = Date.now()
    const delta = Math.min(3, (now-previous)/1000)
    previous = now
    if (status.state==='cleaning' && !document.hidden) {
      status.seconds = Math.min(duration, status.seconds+delta*5)
      status.progress = status.seconds / duration
      status.area = target*status.progress
      if (status.progress >= 1) {
        end(true)
        status.state = 'returning'
        remaining = 5
      }
    } else if (status.state==='returning' && (remaining-=delta)<=0) status.state='charging'
    return status
  }
  function command(op,body) {
    update()
    switch(op) {
      case 'start':
        target = body.scope==='all' ? 57 : rooms.filter(r=>body.rooms.includes(r.id)).reduce((a,r)=>a+r.size,0)*body.passes
        duration = target*67
        Object.assign(status,{state:'cleaning',seconds:0,area:0,progress:0,itinerary:body.rooms.slice()})
        break
      case 'pause': status.state='paused';break
      case 'resume': status.state='cleaning';break
      case 'stop': end(false);status.state='idle';break
      case 'dock': end(false);status.state='returning';remaining=5;break
      case 'setFan': status.fan=body.value;break
      case 'setProfile': status.fan=body.fan;status.water=body.water;break
      case 'setWater': status.water=body.value;break
    }
  }
  return {runs,care,update,command,status}
}
