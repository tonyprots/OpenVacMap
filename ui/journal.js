'use strict'
// Use local calendar dates so daylight saving changes cannot
// shift a cleaning run to another day.
const Journal=(()=>{
  const day=d=>Date.UTC(d.getFullYear(),d.getMonth(),d.getDate())/86400000
  const month=d=>d.getFullYear()*12+d.getMonth()
  const date=(m,n=1)=>new Date(Math.floor(m/12),m%12,n,12)
  const days=m=>date(m+1,0).getDate()
  function merge(old,added){
    const unique=new Map()
    for(const r of [...old,...added]){
      if(!Number.isSafeInteger(r?.start)||r.start<946684800||r.start>4102444800||
         !Number.isFinite(r.area)||r.area<0||r.area>100000||
         !Number.isFinite(r.seconds)||r.seconds<0||r.seconds>604800||typeof r.complete!=='boolean')continue
      unique.set(r.start,{start:r.start,area:r.area,seconds:r.seconds,complete:r.complete,canMap:r.canMap===true})
    }
    return [...unique.values()].sort((a,b)=>b.start-a.start).slice(0,60)
  }
  function period(all,m){
    const byDay=Array.from({length:days(m)},()=>[])
    let area=0,seconds=0,finished=0
    const runs=all.filter(r=>month(new Date(r.start*1000))===m)
    for(const r of runs){
      byDay[new Date(r.start*1000).getDate()-1].push(r)
      area+=r.area;seconds+=r.seconds
      if(r.complete)finished++
    }
    return {runs,byDay,area,seconds,finished,active:byDay.filter(a=>a.length).length}
  }
  function median(list){
    if(!list.length)return null
    const vals=list.slice().sort((a,b)=>a-b),mid=Math.floor(vals.length/2)
    return (vals[mid]+vals[vals.length-1-mid])/2
  }
  function pace(runs){
    const samples=runs.filter(r=>r.complete&&r.area>=5&&r.seconds>=120)
      .map(r=>r.seconds/r.area).filter(n=>n>=12&&n<=420)
    const center=median(samples)
    const fit=samples.filter(n=>n>=center*.5&&n<=center*2)
    return fit.length>=3?median(fit):null
  }
  // These are estimates. Never infer the full floor area
  // from individual rooms or parts of the map.
  function estimate(runs,area,passes){
    const rate=pace(runs)
    if(!rate||!(area>0)||!Number.isFinite(area)||![1,2,3].includes(passes))return null
    const seconds=rate*area*passes
    return seconds>0&&seconds<=86400?Math.max(60,seconds):null
  }
  function remaining(elapsed,percent){
    if(!Number.isFinite(elapsed)||elapsed<60||!Number.isFinite(percent)||percent<5||percent>=100)return null
    const duration=elapsed*(100-percent)/percent
    return duration<=86400?Math.max(60,duration):null
  }
  const grids=new WeakMap()
  function grid(scene){
    if(!scene)return null
    const {width:w,height:h,cells}=scene
    if(![w,h].every(n=>Number.isInteger(n)&&n>=1&&n<=1024)||
      typeof cells!=='string'||cells.length!==Math.ceil(w*h/3)*4)return null
    const known=grids.get(scene)
    if(known&&known.cells===cells&&known.w===w&&known.h===h)return known
    let raw
    try{raw=atob(cells)}catch{return null}
    if(raw.length!==w*h)return null
    const raster=new Int8Array(w*h),sizes=Array(32).fill(0)
    let total=0
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      const b=raw.charCodeAt((h-1-y)*w+x)
      if(b!==255&&(b&7)===7){
        const id=b>>>3
        raster[y*w+x]=id||31
        sizes[id]++;total++
      }else if(b&&(b&7)===1)raster[y*w+x]=-1
    }
    if(!total)return null
    const value={w,h,cells,raster,sizes,total}
    grids.set(scene,value)
    return value
  }
  function areaOf(scene,kind,ids,rectangles){
    const plan=grid(scene)
    if(!plan)return null
    if(kind==='rooms'){
      if(!Array.isArray(ids)||!ids.length||new Set(ids).size!==ids.length||
         ids.some(i=>!Number.isInteger(i)||i<=0||!(plan.sizes[i]>0)))return null
      return ids.reduce((a,i)=>a+plan.sizes[i],0)/400
    }
    if(kind==='all')return plan.total/400
    if(kind!=='zone'||!Array.isArray(rectangles)||!rectangles.length||rectangles.length>4)return null
    const {w,h,raster}=plan
    let total=0
    for(const rect of rectangles){
      if(!Array.isArray(rect)||rect.length!==4||!rect.every(Number.isInteger))return null
      const [x,y,a,b]=rect
      if(x<0||y<0||a>w||b>h||x>=a||y>=b)return null
      for(let j=y;j<b;j++)for(let i=x;i<a;i++)if(raster[j*w+i]>0)total++
    }
    return total/400
  }
  function compatible(base,next){
    return !!base&&!!next&&typeof base.archiveId==='string'&&/^[a-f0-9]{32}$/.test(base.archiveId)&&
      next.archiveId===base.archiveId&&Number.isInteger(base.floor)&&base.floor>=0&&base.floor<=62&&
      base.floor===next.floor&&!!base.scene&&!!next.scene&&
      base.scene.width===next.scene.width&&base.scene.height===next.scene.height
  }
  return {day,month,date,days,merge,period,pace,estimate,remaining,grid,areaOf,compatible}
})()
