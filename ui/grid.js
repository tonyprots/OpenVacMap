/* Actual S7 / S8 grid. Fall back to the PNG for invalid or overly complex data. */
(() => {
  'use strict'

  // V1 stores rows bottom to top. The UI places (0,0) at the top left.
  // Values match vacuum_map_parser_roborock/image_parser.py.
  const OUTSIDE=0, WALL=-1, LOW=-2, INSIDE=-3, SCAN=-4, UNKNOWN=-5
  const roomId=id=>Number.isInteger(id)&&id>=1&&id<=30
  const smallList=(list,max)=>Array.isArray(list)&&list.length<=max
  const number=n=>Math.round(n*10000)/10000
  const attr={'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}
  const escape=value=>value.replace(/[&<>"']/g,ch=>attr[ch])
  const path=(d,fill,attrs='')=>d?`<path d="${d}" fill="${fill}" ${attrs}/>`:''
  const line=points=>points.length?'M'+points.map(([x,y])=>number(x)+' '+number(y)).join('L'):''
  const cache=new WeakMap()

  function kind(byte){
    if(byte===0)return OUTSIDE
    if(byte===7)return SCAN
    if(byte===255)return INSIDE
    switch(byte&7){
      case 0:return LOW
      case 1:return WALL
      case 7:return byte>>>3
      default:return UNKNOWN
    }
  }

  function namesById(rooms){
    const names=new Map()
    for(const {id,name} of rooms){
      if(!roomId(id))continue
      if(names.has(id))return null
      const label=typeof name==='string'?
        name.slice(0,200).replace(/[\p{C}\p{Zl}\p{Zp}]/gu,'').replace(/\s+/gu,' ').trim():''
      names.set(id,label||`${loc('Комната')} `+id)
    }
    return names
  }

  const point=p=>Array.isArray(p)&&p.length===2&&Number.isFinite(p[0])&&Number.isFinite(p[1])&&
    Math.abs(p[0])<=2048&&Math.abs(p[1])<=2048
  function validPaths(paths){
    if(!smallList(paths,128))return false
    let left=12000
    for(const part of paths){
      if(!smallList(part,left)||!part.every(point))return false
      left-=part.length
    }
    return true
  }
  window.validMapPaths=validPaths

  function validGeometry({bot,dock,paths,walls,forbidden,dry}){
    const shapes=(list,n)=>smallList(list,64)&&list.every(part=>
      Array.isArray(part)&&part.length===n&&part.every(point))
    return (bot==null||point(bot))&&(dock==null||point(dock))&&shapes(walls,2)&&
      shapes(forbidden,4)&&shapes(dry,4)&&validPaths(paths)
  }

  // Make two passes around the ring from the most distant vertex. An explicit
  // stack and a shared work limit bound the cost of long zigzags in untrusted input.
  function simplify(points,tolerance,budget){
    const n=points.length
    if(n<=5)return points
    let far=0,split=0
    const [x0,y0]=points[0]
    for(let i=1;i<n;i++){
      const [x,y]=points[i], distance=(x-x0)**2+(y-y0)**2
      if(distance>far){far=distance;split=i}
    }
    const keep=new Uint8Array(n)
    keep[0]=keep[split]=1
    const stack=[0,split,split,n]
    while(stack.length){
      const end=stack.pop(),start=stack.pop()
      if((budget.steps-=end-start)<0)throw new RangeError()
      const [x,y]=points[start],[bx,by]=points[end%n]
      const dx=bx-x,dy=by-y,len=dx*dx+dy*dy
      let best=tolerance*tolerance,which=0
      for(let i=start+1;i<end;i++){
        const wx=points[i][0]-x,wy=points[i][1]-y
        const t=len?Math.min(1,Math.max(0,(wx*dx+wy*dy)/len)):0
        const d=(wx-dx*t)**2+(wy-dy*t)**2
        if(d>best){best=d;which=i}
      }
      if(which){keep[which]=1;stack.push(start,which,which,end)}
    }
    const result=points.filter((_,i)=>keep[i])
    return result.length>=4?result:points
  }

  // Trace cell edges with the region on the right. Always turn right
  // at diagonal contacts to keep separate islands apart.
  function contours(grid,w,h,tolerance,budget){
    const layers=new Map(),stride=w+1,step=[1,stride,-1,-stride]
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      const index=y*w+x,value=grid[index]
      if(!value)continue
      const top=y===0||grid[index-w]!==value,right=x===w-1||grid[index+1]!==value
      const bottom=y===h-1||grid[index+w]!==value,left=x===0||grid[index-1]!==value
      if(!top&&!right&&!bottom&&!left)continue
      if((budget.edges-=top+right+bottom+left)<0)throw new RangeError()
      if(!layers.has(value))layers.set(value,new Set())
      const edges=layers.get(value),v=y*stride+x
      if(top)edges.add(v*4)
      if(right)edges.add((v+1)*4+1)
      if(bottom)edges.add((v+1+stride)*4+2)
      if(left)edges.add((v+stride)*4+3)
    }
    const result=new Map()
    for(const [id,edges] of layers){
      const rings=[]
      for(const first of edges){
        const start=first>>2, points=[]
        let vertex=start,dir=first&3,last=-1
        do{
          if(!edges.delete(vertex*4+dir))throw new RangeError()
          if(last!==dir)points.push([vertex%stride,Math.floor(vertex/stride)])
          vertex+=step[dir]
          if(vertex===start){
            // The first edge of a hole may lie in the middle of a straight segment.
            if(dir===(first&3))points.shift()
            break
          }
          last=dir
          const turn=(dir+1)&3
          if(edges.has(vertex*4+turn))dir=turn
          else if(!edges.has(vertex*4+dir))dir=(dir+3)&3
        }while(true)
        const ring=simplify(points,tolerance,budget)
        if((budget.corners-=ring.length)<0)throw new RangeError()
        rings.push(ring)
      }
      result.set(id,rings)
    }
    return result
  }

  function outline(rings){
    if(!rings)return ''
    return rings.map(points=>{
      let d='M'+points[0].join(' ')
      for(let i=1;i<points.length;i++){
        const [x,y]=points[i],prev=points[i-1]
        d+=x===prev[0]?'V'+y:y===prev[1]?'H'+x:'L'+x+' '+y
      }
      return d+'Z'
    }).join('')
  }

  // These outlines are illustrative. Join nearby wall measurements within
  // one cell of the original readings. Leave the floor and room selection mask intact.
  function wallMask(grid,w,h){
    const mask=new Uint8Array(grid.length)
    const radius=Math.max(w,h)>=64?1:0
    for(let i=0;i<grid.length;i++)if(grid[i]===WALL){
      const x=i%w,y=Math.floor(i/w)
      // Keep an isolated reading near a long wall from turning into a bump
      // when widening the outline. It stays in the obstacle layer.
      if(radius){
        let neighbors=0
        for(let row=Math.max(0,y-1);row<=Math.min(y+1,h-1);row++){
          for(let col=Math.max(0,x-1);col<=Math.min(x+1,w-1);col++){
            if(grid[row*w+col]===WALL&&row*w+col!==i)neighbors++
          }
        }
        if(!neighbors)continue
      }
      for(let row=Math.max(0,y-radius);row<=Math.min(h-1,y+radius);row++){
        mask.fill(1,row*w+Math.max(0,x-radius),row*w+Math.min(w,x+radius+1))
      }
    }
    const queue=new Int32Array(grid.length)
    for(let i=0;i<mask.length;i++)if(mask[i]===1){
      let used=1,x0=w,x1=0,y0=h,y1=0,samples=0
      queue[0]=i;mask[i]=2
      for(let k=0;k<used;k++){
        const j=queue[k],x=j%w,y=Math.floor(j/w)
        x0=Math.min(x,x0);x1=Math.max(x,x1);y0=Math.min(y,y0);y1=Math.max(y,y1)
        if(grid[j]===WALL)samples++
        if(x>0&&mask[j-1]===1){mask[j-1]=2;queue[used++]=j-1}
        if(x+1<w&&mask[j+1]===1){mask[j+1]=2;queue[used++]=j+1}
        if(mask[j-w]===1){mask[j-w]=2;queue[used++]=j-w}
        if(mask[j+w]===1){mask[j+w]=2;queue[used++]=j+w}
      }
      const span=Math.max(x1-x0,y1-y0)+1
      if(span<11||samples<Math.max(8,span*.52)){
        for(let k=0;k<used;k++)mask[queue[k]]=0
      }
    }
    return mask
  }

  // Use anchor points away from the boundary. Alternative positions keep labels
  // in narrow halls without covering the dock or restricted areas.
  function anchors(grid,w,h){
    const clearance=new Uint16Array(grid.length),stats=new Map()
    for(let i=0;i<grid.length;i++){
      const id=grid[i]
      if(id<=0)continue
      const x=i%w,y=Math.floor(i/w)
      if(!stats.has(id))stats.set(id,{x0:w,x1:0,y0:h,y1:0,sx:0,sy:0,area:0,tiles:[]})
      const r=stats.get(id)
      r.x0=Math.min(r.x0,x);r.x1=Math.max(r.x1,x);r.y0=Math.min(r.y0,y);r.y1=Math.max(r.y1,y)
      r.sx+=x;r.sy+=y;r.area++
      clearance[i]=1+Math.min(x&&grid[i-1]===id?clearance[i-1]:0,y&&grid[i-w]===id?clearance[i-w]:0)
    }
    for(let i=grid.length-1;i>=0;i--){
      const id=grid[i]
      if(id<=0)continue
      const x=i%w,y=Math.floor(i/w),r=stats.get(id)
      const dist=clearance[i]=Math.min(clearance[i],1+Math.min(
        x<w-1&&grid[i+1]===id?clearance[i+1]:0,y<h-1&&grid[i+w]===id?clearance[i+w]:0))
      const tile=Math.floor(8*(x-r.x0)/(r.x1-r.x0+1))+8*Math.floor(8*(y-r.y0)/(r.y1-r.y0+1))
      const score=dist-.47*Math.sqrt((x-r.sx/r.area)**2+(y-r.sy/r.area)**2)
      if(!r.tiles[tile]||score>r.tiles[tile].score)r.tiles[tile]={point:[x+.5,y+.5],score}
    }
    for(const entry of stats.values())entry.tiles=entry.tiles.filter(Boolean).sort((a,b)=>b.score-a.score)
    return stats
  }

  // The cache releases the map on sign-out. Rotation only updates projection,
  // face visibility and label positions. The raster stays decoded.
  function geometry(scene){
    const {width:w,height:h,cells}=scene
    const saved=cache.get(scene)
    if(saved&&saved.cells===cells&&saved.w===w&&saved.h===h)return saved
    if(![w,h].every(n=>Number.isInteger(n)&&n>0&&n<=1024)||
        typeof cells!=='string'||cells.length!==Math.ceil(w*h/3)*4)return null
    const raw=atob(cells)
    if(raw.length!==w*h)return null
    const grid=new Int8Array(w*h), footprint=new Uint8Array(w*h)
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      const index=y*w+x
      grid[index]=kind(raw.charCodeAt((h-1-y)*w+x))
      footprint[index]=grid[index]!==OUTSIDE?1:0
    }
    const budget={edges:130000,corners:40000,steps:1800000}
    const layers=contours(grid,w,h,.64,budget)
    if(!layers.size)return null
    const shapes=new Map()
    for(const [id,rings] of layers)shapes.set(id,outline(rings))
    const base=outline(contours(footprint,w,h,.86,budget).get(1))
    const walls=layers.has(WALL)?contours(wallMask(grid,w,h),w,h,Math.max(w,h)>=64?1.12:.64,budget).get(2)||[]:[]
    const wall=outline(walls)
    const model={w,h,cells,grid,base,walls,wall,shapes,stats:anchors(grid,w,h)}
    cache.set(scene,model)
    return model
  }
  const colors=[
    ['#e2edf9','#c5d8ee'],['#e1f1ec','#bdddd7'],['#faf0df','#e8d4b8'],
    ['#ede7f7','#d7d0e9'],['#ebf2da','#cbdcbf'],['#f7e9e3','#e6ccbf'],
    ['#edf0f2','#dce3e9'],['#c3dfff','#85b7ff']
  ]
  // Use the segment under the robot center. Never guess a room in an unlabeled passage.
  window.robotSegment=scene=>{
    if(!point(scene?.bot))return null
    const [x,y]=scene.bot.map(Math.floor)
    if(x<0||y<0||x>=scene.width||y>=scene.height)return null
    try{
      const model=geometry(scene)
      const id=model?.grid[y*model.w+x]
      return roomId(id)?id:null
    }catch{return null}
  }
  window.fitsOnFloor=(scene,item)=>{
    const model=geometry(scene)
    if(!model||!item||![item.x,item.y,item.w,item.h].every(Number.isInteger)||
      ![0,90,180,270].includes(item.angle)||item.w<2||item.h<2||item.w>96||item.h>96||item.w%2||item.h%2)return false
    const {x,y,angle}=item, w=(angle%180?item.h:item.w)/2,h=(angle%180?item.w:item.h)/2
    if(x-w<0||x+w>model.w||y-h<0||y+h>model.h)return false
    const id=model.grid[y*model.w+x]
    if(!roomId(id)&&id!==SCAN)return false
    for(let i=y-h;i<y+h;i++)for(let j=x-w;j<x+w;j++){
      if(model.grid[i*model.w+j]!==id)return false
    }
    return true
  }
  function projection(w,h,raised,angle){
    const radians=(angle%360+(raised?22:0))*Math.PI/180
    const tilt=raised ? .725 : 1
    const precision=n=>Math.round(n*1e9)/1e9
    const a=precision(Math.cos(radians)),c=precision(-Math.sin(radians))
    const b=precision(-c*tilt),d=precision(a*tilt)
    const span=Math.abs(a)*w+Math.abs(c)*h,rise=Math.abs(b)*w+Math.abs(d)*h
    const u=Math.max(span/750,rise/520)
    const lift=raised?Math.min(u*18,6):0
    const left=Math.min(0,a*w)+Math.min(0,c*h)-30*u
    const top=Math.min(0,b*w)+Math.min(0,d*h)-30*u-lift
    const width=span+60*u,height=rise+60*u+lift
    const det=a*d-b*c
    const project=([x,y])=>[a*x+c*y,b*x+d*y]
    const inverse=(x,y)=>[(d*x-c*y)/det,(a*y-b*x)/det]
    const matrix=`matrix(${a} ${b} ${c} ${d} 0 0)`
    const group=(markup,offset=0)=>markup?
      `<g transform="translate(0 ${number(offset)}) ${matrix}">${markup}</g>`:''
    return {project,inverse,matrix,group,u,tilt,left,top,width,height,lift,raised}
  }

  function definitions({u,left,top,width,height}){
    const ramps=colors.map(([a,b],n)=>
      `<linearGradient id="live-floor-${n}" x2=".37" y2="1"><stop stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient>`).join('')
    const shadow=`<filter id="live-shadow" filterUnits="userSpaceOnUse" x="${left}" y="${top}" width="${width}" height="${height}"><feGaussianBlur stdDeviation="${4*u}"/></filter>`
    const pattern=`<pattern id="live-dry" patternUnits="userSpaceOnUse" width="${7*u}" height="${7*u}" patternTransform="rotate(42)"><rect width="${2.5*u}" height="${7*u}" fill="#b95613" opacity=".53"/></pattern>`
    return '<defs>'+ramps+shadow+pattern+'</defs>'
  }

  // Outer edges and openings have opposite winding. In both cases only
  // edges with decreasing projected X face the viewer.
  function structure({wall,walls},{project,group,u,lift,tilt,raised}){
    if(!wall)return ''
    if(!raised)return group(path(wall,'#697c90',`stroke="#586b7f" stroke-width="${.7*u}"`))
    const faces=[]
    for(const ring of walls){
      let [x,y]=project(ring[ring.length-1])
      for(const point of ring){
        const [tx,ty]=project(point)
        if(tx<x-1e-6){
          const dx=tx-x,dy=(ty-y)/tilt
          const light=dy/Math.hypot(dx,dy)
          const fill=light>.75?'#899db3':light>.28?'#98acbf':light>-.28?'#b4c4d2':light>-.75?'#c2ceda':'#d0dbe5'
          const d=`M${number(x)} ${number(y)}L${number(tx)} ${number(ty)}v${-number(lift)}L${number(x)} ${number(y-lift)}Z`
          faces.push({y:y+ty,fill,d})
        }
        x=tx;y=ty
      }
    }
    faces.sort((a,b)=>a.y-b.y)
    let sides='',color='',commands=''
    for(const face of faces){
      if(face.fill!==color){
        sides+=path(commands,color,`stroke="${color}"`)
        commands='';color=face.fill
      }
      commands+=face.d
    }
    sides+=path(commands,color,`stroke="${color}"`)
    const roof=path(wall,'#fbfcfe',`stroke="#8397ac" stroke-width="${.84*u}"`)
    return `<g class="map-facades" stroke-width="${.65*u}">${sides}</g>`+
      group(roof,-lift)
  }

  const surfaces={
    oak:`<pattern id="live-oak" patternUnits="userSpaceOnUse" width="56" height="16">
      <rect width="56" height="16" fill="#e1ceb5"/>
      <path d="M0 0H19V4H0ZM14 8H42V12H14Z" fill="#f3e5cf" opacity=".6"/>
      <path d="M0 4H31V8H0ZM38 12H56V16H38Z" fill="#b68862" opacity=".12"/>
      <path d="M0 0H56M0 4H56M0 8H56M0 12H56M19 0v4m28-4v4M3 4v4m28-4v4M14 8v4m28-4v4M10 12v4m28-4v4" stroke="#967454" stroke-opacity=".38" stroke-width=".28"/>
      <path d="M1 1q8 .7 15 .1M24 2q8-1 19 0M3 6h21M19 10q8 .9 20 0M14 15h18" stroke="#fff9ee" stroke-opacity=".52" stroke-width=".23" fill="none"/></pattern>`,
    tile:`<pattern id="live-tile" patternUnits="userSpaceOnUse" width="12" height="12">
      <rect width="12" height="12" fill="#cedadb"/><path d="M0 12V0H12" fill="none" stroke="#869fa1" stroke-width=".65"/>
      <path d="M.36 12V.36H12" fill="none" stroke="#f7fcfc" stroke-width=".55"/></pattern>`,
    fabric:`<pattern id="live-fabric" patternUnits="userSpaceOnUse" width="2.3" height="2.3" patternTransform="rotate(32)">
      <rect width="2.3" height="2.3" fill="#c6c7d2"/><path d="M0 0V2.3M1.15 0V2.3" stroke="#f5f3f5" stroke-width=".46"/>
      <path d="M0 1.15H2.3" stroke="#5d687c" stroke-opacity=".36" stroke-width=".5"/></pattern>`
  }

  // In a V1 carpet mask the least significant bit is the first cell of the bottom row.
  // Draw runs of cells along each row. Skip a corrupt layer if needed.
  function carpetLayer(encoded,{w,h,grid}){
    if(typeof encoded!=='string'||encoded.length!==Math.ceil(Math.ceil(w*h/8)/3)*4)return ''
    let bits
    try {bits=atob(encoded)} catch{return ''}
    if(bits.length!==Math.ceil(w*h/8))return ''
    let d=''
    for(let y=0;y<h;y++){
      let start=-1
      for(let x=0;x<=w;x++){
        const i=(h-y-1)*w+x, cell=grid[y*w+x]
        if(x<w&&(cell>0||cell===SCAN)&&(bits.charCodeAt(i>>3)&(1<<(i&7)))){
          if(start===-1)start=x
        }else if(start!==-1){
          d+=`M${start} ${y}h${x-start}v1H${start}Z`
          start=-1
          if(d.length>160000)return ''
        }
      }
    }
    return path(d,'url(#live-fabric)','data-carpet="robot" opacity=".78"')
  }

  function floorLayers(model,names,picks,{u,raised,group,matrix},zoning,materials){
    let floor='',obstacles=''
    for(const [id,d] of model.shapes){
      if(id===WALL||id===LOW||id===UNKNOWN){
        const color=id===WALL?(raised?'#8f9fac':'#788b9e'):id===LOW?'#b3c2cc':'#cbd2d9'
        obstacles+=path(d,color,`stroke="${color}" stroke-width="${.42*u}"`)
        continue
      }
      const known=names.has(id),chosen=known&&picks.has(id)
      const tint=chosen?7:id>0?(id+2)%6:6
      const link=known?`data-room="${id}"`:'data-unassigned="1"'
      const stroke=chosen?'#155acb':id===SCAN?'#acbdc8':colors[tint][1]
      const material=materials?.[id]
      const fill=!chosen&&Object.hasOwn(surfaces,material)?`url(#live-${material})`:
        id===SCAN?'#dce4eb':`url(#live-floor-${tint})`
      const layer=path(d,fill,`fill-rule="evenodd" stroke="${stroke}" stroke-width="${(chosen?3.1:.7)*u}"`)
      const hover=known&&!zoning?path(d,'#4286dc','fill-rule="evenodd" class="plan-tint" fill-opacity="0"'):''
      floor+=`<g class="plan-room" cursor="${zoning?'crosshair':'pointer'}" ${link}>`+layer+hover+'</g>'
    }
    const slab=path(model.base,'#e1e8ed','fill-rule="evenodd"')
    const apron=path(model.base,raised?'#aab9c7':'#d1dce4',`stroke="#b8c5d0" stroke-width="${1.2*u}"`)
    const projectedShadow=`<g filter="url(#live-shadow)" opacity="${raised ? .25 : .14}">`+
      group(path(model.base,'#28405a'),(raised?10:4)*u)+'</g>'
    return '<g pointer-events="none">'+projectedShadow+group(apron,(raised?4.3:1.4)*u)+group(slab)+'</g>'+
      `<g id="map-plane" transform="${matrix}">${floor}<g pointer-events="none">${obstacles}</g></g>`
  }

  function areaOverlay(zone,w,h,u,active=true){
    if(zone==null)return ''
    if(!smallList(zone,4)||zone.length!==4||!zone.every(Number.isFinite))throw new RangeError()
    const [x0,y0,x1,y1]=zone
    if(Math.min(x0,x1)<0||Math.min(y0,y1)<0||Math.max(x0,x1)>w||Math.max(y0,y1)>h)return ''
    const corners=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]
    const d=line(corners)+'Z'
    if(!active)return '<g class="map-zone fixed">'+
      path(d,'#117875',`fill-opacity=".17" stroke="white" stroke-width="${4*u}"`)+
      path(d,'none',`stroke="#0c6667" stroke-width="${2.5*u}" stroke-dasharray="${6*u} ${3*u}"`)+'</g>'
    return '<g class="map-zone">'+
      path(d,'#1674ec',`fill-opacity=".20" stroke="#fff" stroke-width="${4.5*u}"`)+
      path(d,'none',`stroke="#145fcc" stroke-width="${2.7*u}"`)+
      corners.map(([x,y])=>`<circle cx="${x}" cy="${y}" r="${4.6*u}" fill="white" stroke="#175bb9" stroke-width="${2*u}"/>`).join('')+'</g>'
  }

  function exclusions({forbidden,dry,walls},u){
    let result=''
    for(const shape of forbidden)result+=path(line(shape)+'Z','#da3e31',`fill-opacity=".24" stroke="#b62920" stroke-width="${2.1*u}"`)
    for(const shape of dry)result+=path(line(shape)+'Z','url(#live-dry)',`stroke="#9e4813" stroke-width="${2*u}"`)
    for(const shape of walls)result+=path(line(shape),'none',`stroke="#be322a" stroke-width="${3.5*u}" stroke-linecap="round"`)
    return result?'<g class="map-limits">'+result+'</g>':''
  }

  // 35 cm is about 7 cells. Keep the marker legible when zoomed out
  // and increase its screen diameter by 12 px over the full zoom range.
  function pinScale(unit,zoom){
    const z=Number.isFinite(zoom)?Math.max(1,Math.min(5,zoom)):1
    const diameter=Math.max(22,Math.min(26,7/unit))+12*Math.log(z)/Math.log(5)
    return diameter*unit/(24*z)
  }

  // clientWidth/Height precede the outer CSS scale. Robot movement
  // changes the parent translation. Resizing affects only the child.
  window.resizeMapPins=(svg,zoom)=>{
    if(!svg?.querySelectorAll)return
    const box=svg.viewBox?.baseVal
    const unit=box&&Math.max(box.width/svg.clientWidth,box.height/svg.clientHeight)
    for(const node of svg.querySelectorAll('[data-pin] > [data-pin-unit]')){
      const u=Number.isFinite(unit)&&unit>0?unit:Number(node.getAttribute('data-pin-unit'))
      if(!(u>0&&u<=2048))continue
      const transform=`scale(${pinScale(u,zoom)})`
      if(node.getAttribute('transform')!==transform)node.setAttribute('transform',transform)
    }
    // Zooming in leaves more room for names. Grow labels just enough
    // for readability while keeping the route visible.
    if(Number.isFinite(unit)&&unit>0&&Number.isFinite(zoom)&&zoom>=1){
      for(const node of svg.querySelectorAll('[data-label-unit]')){
        const base=Number(node.getAttribute('data-label-unit'))
        const scale=Math.min(base,Math.max(base/zoom,unit*1.12/zoom))
        const transform=`scale(${scale})`
        if(node.getAttribute('transform')!==transform)node.setAttribute('transform',transform)
      }
    }
  }

  function markers(bot,dock,{u,project},occupied,zoom){
    const robot=bot&&project(bot),base=dock&&project(dock)
    const together=robot&&base&&Math.hypot(robot[0]-base[0],robot[1]-base[1])<Math.min(3.5,12*u)
    function pin(kind,[x,y],title,drawing){
      // Reserve space at the initial scale to keep names steady while zooming.
      occupied.push({x,y,w:26*u,h:26*u})
      return `<g data-pin="${kind}" transform="translate(${number(x)} ${number(y)})">`+
        `<g data-pin-unit="${u}" transform="scale(${pinScale(u,zoom)})"><title>${title}</title>${drawing}</g></g>`
    }
    const bolt=path('M1 -6L-4 1H-1L-2 6L4 -1H1Z','#fff')
    let result=''
    if(base)result+=pin('dock',base,loc('База'),
      '<rect x="-9" y="-9" width="18" height="18" rx="5" fill="#23465c" stroke="#fff" stroke-width="1.6"/>'+bolt)
    if(robot)result+=pin('robot',robot,together?loc('Пылесос у базы'):loc('Пылесос'),
      '<circle r="11.1" fill="#fff" stroke="#1158c5" stroke-width="1.8"/>'+
      '<circle r="8.5" fill="#f4f8fc" stroke="#c1d0df" stroke-width=".8"/>'+
      (together?'<circle r="7" fill="#137865"/>'+bolt:
        '<path d="M-8 2H8" stroke="#c4d2e0"/><rect x="-2.5" y="5" width="5" height="1.6" rx=".8" fill="#92a8c0"/>'+
        '<circle cy="-2.4" r="4.1" fill="#d2e2f5"/><circle cy="-2.8" r="3.3" fill="#115dc4"/><circle cx="-.9" cy="-3.7" r="1.1" fill="#7abffa"/>'))
    return result
  }
  function badge(name,chosen,compact,u){
    const limit=compact?10:17
    const text=Array.from(name)
    const short=text.length>limit?text.slice(0,limit-1).join('')+'…':name
    const units=Array.from(short).reduce((sum,ch)=>sum+(
      /[ЖШЩМЫФЮД@W]/u.test(ch)?13:/[. :,il]/u.test(ch)?5:/[^\p{Script=Cyrillic}\p{Script=Latin}0-9]/u.test(ch)?15:9),0)
    const width=Math.ceil(units*(compact ? .92 : 1))+(chosen?38:22),height=compact?26:30
    const rect=`<rect x="${-width/2}" y="${-height/2}" width="${width}" height="${height}" rx="9"`
    const markup=`<g data-label-unit="${u}" transform="scale(${u})"><title>${escape(name)}</title>`+
      rect+' transform="translate(0 2)" fill="#223952" opacity=".11"/>'+
      rect+` fill="${chosen?'#1559cc':'#fff'}" stroke="${chosen?'#fff':'#21364e'}" stroke-opacity="${chosen?1:.13}"/>`+
      (chosen?path('M'+(-width/2+9)+' 0l4 4 7-8','none','stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'):'')+
      `<text x="${chosen?8:0}" y="0" text-anchor="middle" dominant-baseline="central" fill="${chosen?'white':'#1b2c3c'}" font-size="${compact?13:14}" font-weight="600" font-family="-apple-system, system-ui, sans-serif">${escape(short)}</text></g>`
    return {w:width*u,h:height*u,markup}
  }

  function labels(model,names,picks,frame,occupied){
    const {u,left,top,width,height,project,inverse}=frame
    const list=[...model.stats].filter(([id])=>names.has(id))
    list.sort(([a,r],[b,s])=>Number(picks.has(b))-Number(picks.has(a))||s.area-r.area)
    let result=''
    for(const [id,room] of list){
      let best=null,high=-Infinity
      for(const compact of [false,true]){
        const {w,h,markup}=badge(names.get(id),picks.has(id),compact,u)
        for(const {point,score} of room.tiles){
          const [x,y]=project(point)
          if(x-w/2<left||x+w/2>left+width||y-h/2<top||y+h/2>top+height)continue
          if(occupied.some(item=>Math.abs(x-item.x)<(w+item.w)/2+7*u&&Math.abs(y-item.y)<(h+item.h)/2+7*u))continue
          let outside=0
          for(const dx of [-.47,0,.47])for(const dy of [-.45,0,.45]){
            const [px,py]=inverse(x+w*dx,y+h*dy)
            if(px<0||px>=model.w||py<0||py>=model.h||model.grid[Math.floor(py)*model.w+Math.floor(px)]!==id)outside++
          }
          const weight=score/u-8*outside-(compact?6:0)
          if(weight>high){high=weight;best={x,y,w,h,markup}}
        }
      }
      if(!best)continue
      result+=`<g data-room="${id}" cursor="pointer" transform="translate(${number(best.x)} ${number(best.y)})">${best.markup}</g>`
      occupied.push(best)
    }
    return result
  }

  function render({scene,rooms=[],selected=[],view='2d',angle=0,zoom=1,zone=null,zoning=false,showLabels=true,showPath=true,
                   showCarpet=true,decor=null,fixed=[],activeZoneIndex=0}){
    if(!scene||!smallList(rooms,64)||!smallList(selected,64)||!Number.isFinite(angle))return ''
    const {bot,dock,paths=[],walls=[],forbidden=[],dry=[]}=scene
    const names=namesById(rooms),picks=new Set(selected.filter(roomId))
    const limits={walls,forbidden,dry}
    if(!names||!validGeometry({bot,dock,paths,...limits}))return ''
    const model=geometry(scene)
    if(!model)return ''
    const frame=projection(model.w,model.h,view==='3d',angle)
    const {raised,project,group,u,left,top,width,height}=frame
    const floor=floorLayers(model,names,picks,frame,zoning,decor?.materials)
    const carpet=showCarpet?carpetLayer(scene.carpet,model):''
    const items=smallList(decor?.items,32)?decor.items.filter(f=>window.fitsOnFloor(scene,f)):[]
    const active=items.find(f=>f===decor.items[decor.selected])
    const outline=active?`<rect x="${active.x-active.w/2-1}" y="${active.y-active.h/2-1}" width="${active.w+2}" height="${active.h+2}" rx="2" transform="rotate(${active.angle} ${active.x} ${active.y})" fill="none" stroke="#155acb" stroke-width=".74" stroke-dasharray="2 1"/>`:''
    const furniture=(items.length?window.drawFurniture?.(items,raised,angle)||'':'')+outline
    const materials=carpet||decor?'<defs>'+Object.values(surfaces).join('')+'</defs>':''
    const shadow=raised&&model.wall?`<g filter="url(#live-shadow)" opacity=".32">`+
      group(path(model.wall,'#18314f'),4*u)+'</g>':''
    const track=showPath?path(paths.filter(p=>p.length>1).map(line).join(''),'none',
      `stroke="#1560cc" stroke-width="${1.85*u}" stroke-linecap="round" stroke-linejoin="round" opacity=".92"`):''
    const occupied=[...forbidden,...dry,...walls].map(shape=>{
      const points=shape.map(project)
      const xs=points.map(p=>p[0]),ys=points.map(p=>p[1])
      const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys)
      return {x:(x0+x1)/2,y:(y0+y1)/2,w:x1-x0,h:y1-y0}
    })
    const pins=markers(bot,dock,frame,occupied,zoom)
    const editing=Number.isInteger(decor?.selected)
    const occupancies=occupied.slice()
    for(const f of items){
      const [x,y]=project([f.x,f.y]),w=f.angle%180?f.h:f.w,h=f.angle%180?f.w:f.h
      occupancies.push({x,y,w,h:h*frame.tilt})
    }
    const namesLayer=showLabels&&!zoning&&!editing?labels(model,names,picks,frame,occupancies):''
    // Draw restriction boundaries last, above walls, zones and markers.
    if(!smallList(fixed,3)||!Number.isInteger(activeZoneIndex)||activeZoneIndex<0||activeZoneIndex>fixed.length)return ''
    const zoneLayer=fixed.map(r=>areaOverlay(r,model.w,model.h,u,false)).join('')+areaOverlay(zone,model.w,model.h,u)
    const numbered=fixed.slice()
    if(zone)numbered.splice(activeZoneIndex,0,zone)
    const zoneNumbers=!fixed.length?'':numbered.map(([l,t,r,b],i)=>{
      const [x,y]=project([(l+r)/2,(t+b)/2])
      return `<g class="zone-number" transform="translate(${x} ${y})"><g data-label-unit="${u}" transform="scale(${u})">`+
        `<circle r="11" fill="${i===activeZoneIndex?'#145fcc':'#0c6667'}" stroke="white" stroke-width="1.7"/>`+
        `<text fill="white" text-anchor="middle" y="5" font-size="14" font-weight="600">${i+1}</text></g></g>`
    }).join('')
    const bounds=[left,top,width,height].map(number).join(' ')
    return `<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" viewBox="${bounds}" aria-label="${loc('Карта Roborock')}" stroke-linejoin="round">`+
      definitions(frame)+materials+floor+'<g pointer-events="none">'+group(carpet+furniture)+shadow+group(track)+structure(model,frame)+
      group(zoneLayer)+zoneNumbers+pins+'</g>'+namesLayer+'<g pointer-events="none">'+group(exclusions(limits,u))+'</g></svg>'
  }
  window.devicePlan=options=>{
    try{
      const svg=render(options)
      return svg.length<=1500000?svg:''
    }catch{return ''}
  }
})()
