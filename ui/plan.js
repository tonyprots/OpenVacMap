/* Fictional apartment. Geometry and route coordinates are in centimeters. */
(() => {
  'use strict'
  const rooms = localizedTable(()=>[
    [16, loc('Гостиная'), 'M0 0H66V-54H338V0H410V620H0Z', 'oak', 219, 344, 154],
    [17, loc('Кухня'), 'M410 0H730V370H410Z', 'stone', 521, 121, 116],
    [18, loc('Спальня'), 'M730 0H1080V500H730Z', 'oak', 932, 314, 143],
    [19, loc('Прихожая'), 'M410 370H730V670H410Z', 'slate', 569, 526, 166],
    [20, loc('Ванная'), 'M730 500H1060V680H730Z', 'aqua', 861, 592, 131],
  ])
  const slab = 'M0 0H66V-54H338V0H1080V500H1060V680H730V670H410V620H0Z'
  const base = [357, 44]
  const foyer = [555, 440]
  const segments = {
    16: [base,[357,76],[100,76],[100,-24],[311,-24],[311,1],[101,1],
      [101,26],[313,26],[313,50],[106,50],[106,90],[342,90],[342,353],[122,353],
      [122,119],[313,119],[313,146],[123,146],[123,173],[313,173],[313,200],[264,200],
      [264,225],[314,225],[314,252],[265,252],[265,278],[314,278],[314,305],[125,305],
      [125,328],[315,328],[315,375],[30,375],[30,399],[381,399],[381,424],[30,424],
      [30,449],[381,449],[381,474],[30,474],[30,499],[381,499],[381,524],[30,524],
      [30,549],[381,549],[381,449]],
    17: [[555,340],[443,340],[443,93],[617,93],[617,119],[443,119],
      [443,145],[617,145],[617,171],[443,171],[443,198],[480,198],[480,224],[443,224],
      [443,250],[480,250],[480,276],[443,276],[443,302],[480,302],[480,328],
      [693,328],[693,163],[666,163],[666,302],[641,302],[641,165],[641,341],[555,341]],
    18: [[761,437],[1050,437],[1050,409],[762,409],[762,382],[1050,382],[1050,355],
      [762,355],[762,327],[1050,327],[1050,301],[762,301],[762,275],[1050,275],
      [1050,249],[762,249],[762,222],[791,222],[791,82],[762,82],[762,249],[762,437]],
    19: [[555,416],[451,416],[451,626],[617,626],[617,602],[451,602],[451,578],[617,578],
      [617,554],[451,554],[451,530],[616,530],[616,506],[451,506],[451,482],[695,482],
      [695,456],[450,456],[450,430],[695,430],[695,406],[555,406]],
    20: [[761,572],[761,645],[931,645],[931,620],[761,620],[761,596],[931,596],
      [931,574],[777,574],[777,545],[761,545],[761,572]]
  }
  const access = {
    16: [[380,449]], 17: [[555,340]], 18: [[761,437]], 19: [[555,416]],
    20: [[577,440],[577,570],[761,570]]
  }
  const toHall = [base, [357,73], [337,89], [337,449], foyer]
  function route(itinerary) {
    const targets = [16, 19, 17, 18, 20].filter(id => !itinerary?.length || itinerary.includes(id))
    const path = targets.includes(16) ? [] : [...toHall]
    for (const id of targets) {
      if (id !== 16) path.push(...access[id])
      path.push(...segments[id])
      if (id !== 16) path.push(...access[id].slice().reverse())
      path.push(foyer)
    }
    return path.concat(toHall.slice().reverse())
  }

  // The same sample apartment in archive grid format. Never used in live sessions.
  window.demoArchive=run=>{
    const width=220,height=152,raw=new Uint8Array(width*height)
    const paths=rooms.map(([id,,path])=>[id,new Path2D(path)])
    const ctx=document.createElement('canvas').getContext('2d')
    for(let y=0;y<height;y++)for(let x=0;x<width;x++){
      const segment=paths.find(([,p])=>ctx.isPointInPath(p,x*5-8,y*5-58))
      if(!segment)continue
      const k=(height-y-1)*width+x
      raw[k]=segment[0]*8+7
    }
    const path=route(run.rooms).map(([x,y])=>[x/5+2,y/5+12])
    return {start:run.start,archiveId:'d'.repeat(32),floor:0,
      scene:{width,height,cells:btoa(String.fromCharCode(...raw)),paths:[path],dock:[base[0]/5+2,base[1]/5+12]}}
  }

  function sweep(points, progress) {
    const distances = points.map(([x, y], i) => i ? Math.hypot(x - points[i-1][0], y - points[i-1][1]) : 0)
    let remaining = distances.reduce((a,b) => a+b, 0) * Math.max(0, Math.min(1, Number(progress) || 0))
    const current = [points[0]]
    for (let i=1; i<points.length; i++) {
      if (remaining < distances[i]) {
        const part = remaining / distances[i]
        current.push(points[i-1].map((v,j) => v + part * (points[i][j]-v)))
        break
      }
      remaining -= distances[i]
      current.push(points[i])
    }
    return current
  }

  // Round route corners without moving the endpoints.
  function tracePath(points) {
    const near = ([x,y],[a,b]) => {
      const ratio = Math.min(.5, 10 / Math.hypot(a-x,b-y))
      return [(x+ratio*(a-x)).toFixed(2), (y+ratio*(b-y)).toFixed(2)]
    }
    let d='M'+points[0]
    for (let i=1;i<points.length-1;i++) {
      const p=points[i]
      d+='L'+near(p,points[i-1])+'Q'+p+' '+near(p,points[i+1])
    }
    return d+'L'+points.at(-1).map(n=>n.toFixed(2))
  }

  const ref = id => 'url(#orb-' + id + ')'
  const rect = (x,y,w,h,fill,r=0,extra='') =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" ${extra}/>`
  const circle = (x,y,r,fill,extra='') => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" ${extra}/>`
  const path = (d,fill,extra='') => `<path d="${d}" fill="${fill}" ${extra}/>`
  const pattern = (id,w,h,content) =>
    `<pattern id="orb-${id}" patternUnits="userSpaceOnUse" width="${w}" height="${h}">${content}</pattern>`
  const materials = {
    linen: ['#fcfcfa','#ebedec','#c3cbca'],
    weave: ['#d8dddb','#b6c4c5','#91a3a5'],
    blue: ['#a1bccd','#7592ab','#47647c'],
    ash: ['#e7d4be','#d5b798','#b19172'],
    grey: ['#697885','#45515a','#24323c'],
    sage: ['#bacac3','#8fa99e','#68867a']
  }
  const gradients = Object.entries(materials).map(([id,[a,b,c]]) =>
    `<linearGradient id="orb-${id}" x2=".28" y2="1"><stop stop-color="${a}"/><stop offset=".78" stop-color="${b}"/><stop offset="1" stop-color="${c}"/></linearGradient>`
  ).join('')
  const shadows = [[1,2,2,.22],[4,6,6,.22],[3,12,16,.21]].map(([x,y,r,a],i) =>
    `<filter id="orb-drop${i}" x="-75%" y="-70%" width="260%" height="290%" color-interpolation-filters="sRGB"><feDropShadow dx="${x}" dy="${y}" stdDeviation="${r}" flood-color="#273544" flood-opacity="${a}"/></filter>`
  ).join('')
  const tile = (id,c) => pattern(id,53,53,rect(0,0,53,53,c)+path('M0 53V0H53','none','stroke="#fff" stroke-opacity=".85" stroke-width="2.4"'))
  const oak = pattern('oak',208,84, rect(0,0,208,84,'#e5d6c3')+
    rect(0,14,208,14,'#deceb9')+rect(0,42,208,14,'#eedfcd')+rect(0,70,208,14,'#e2d0bd')+
    path('M0 0H208M0 14H208M0 28H208M0 42H208M0 56H208M0 70H208M24 0v14M123 14v14M73 28v14M155 42v14M13 56v14M109 70v14','none','stroke="#ac9172" stroke-opacity=".38" stroke-width=".92"')+
    path('M25 35q21 -3 46 0t62 1M63 20q26 3 52 0M3 9h75M74 63h94M124 75h62M152 46h32','none','stroke="#fffcf3" stroke-opacity=".62" stroke-width=".8"'))
  const defs = '<defs>'+gradients+shadows+oak+tile('stone','#e1dfd7')+tile('slate','#d7d9d9')+tile('aqua','#c1d4d7')+
    pattern('rug',6,6,rect(0,0,6,6,'#d6cec2')+path('M0 1H6M1 0V6','none','stroke="#ebe5dd" stroke-width="1.7"'))+
    '</defs>'
  const roomBody = (d,material,id,chosen) =>
    `<g class="plan-room" data-room="${id}" cursor="pointer">` + path(d,ref(material)) +
    path(d,'#80b7ff',`class="plan-tint" fill-opacity="${chosen ? .48 : 0}" stroke="${chosen?'#1559d6':'none'}" stroke-width="23"`)+'</g>'

  function build(raised) {
    const a=raised ? .9563 : 1, b=raised ? .2266 : 0, c=raised ? -.2924 : 0, d=raised ? .7416 : 1
    const lift=raised ? .632 : 0
    const xy = (x,y,z=0) => [a*x+c*y,b*x+d*y-lift*z]
    const layer = (z,content,extra='') => `<g transform="matrix(${a} ${b} ${c} ${d} 0 ${-lift*z})" ${extra}>${content}</g>`
    const cast = (content,k=1) => `<g filter="${ref('drop'+k)}">${content}</g>`
    const fill = material => materials[material] ? ref(material) : material
    function box(x,y,w,h,height,material,r=0,z=0,shadow=false) {
      const color=materials[material]?.[2] || (material==='wall'?'#bcc6cd':'#b0b8b9')
      const face=material==='wall'?'#ffffff':fill(material)
      const corner=Math.min(w/2,h/2,r)
      const front=xy(x+w-corner,y+h,z)
      const side=xy(x+w,y+corner,z)
      const left=xy(x+corner,y+h,z)
      const extent=height*lift
      const edge=raised ? path(`M${left} L${front} Q${xy(x+w,y+h,z)} ${xy(x+w,y+h-corner,z)} L${side} v${-extent} L${xy(x+corner,y+h,z+height)}Z`,color)+
        path(`M${xy(x+w,y+h-corner,z)} L${side}v${-extent}L${xy(x+w,y+h-corner,z+height)}Z`,'#263643','opacity=".19"') : ''
      const top=layer(z+height,rect(x,y,w,h,face,r,material==='wall'?'stroke="#aab7bf" stroke-width=".9"':'stroke="#53616c" stroke-opacity=".22" stroke-width="1.1"'))
      return shadow ? cast(edge+top) : edge+top
    }
    function plant(x,y,size,z=0) {
      let leaves = circle(0,0,14,'#feffff')+circle(0,0,11,'#645547')
      for(let i=0;i<13;i++) {
        const radius=i<7?1:.64
        const hue=['#577967','#829e79','#355f4f','#6d9670','#9eb48d'][i%5]
        leaves+=`<g transform="rotate(${i*137}) scale(${radius})">`+
          path('M0 2C-9-5-13-19 1-30C12-17 9-4 0 2',hue)+
          path('M0 0L1-27Q6-15 0 0','#e8efd8','opacity=".26"')+'</g>'
      }
      return cast(`<g transform="translate(${xy(x,y,z+size/2)}) scale(${size/30})">${leaves}</g>`)
    }
    function cushion(x,y,angle,hue,z=48) {
      return layer(z,cast(`<g transform="translate(${x} ${y}) rotate(${angle})">`+
        path('M-16 -16Q-2-12 15-16Q12 1 16 15Q-2 12-15 16Q-12 1-16-16',ref(hue),'stroke="#53616c" stroke-opacity=".22"')+'</g>',0))
    }
    function wall(x,y,w,h,z=51) { return box(x,y,w,h,z,'wall') }
    function windowPane(x,y,w) {
      return box(x,y,w,14,21,'wall')+layer(22,rect(x,y+3,w,8,'#a4c4d2'))+
        layer(46,rect(x,y+4,w,5,'#fcfdfd',1,'stroke="#9caeb7" stroke-width="1.2"'))+
        box(x+w/2-2,y+4,4,5,25,'wall',0,21)
    }

    let front = ''
    const shadow = layer(-8,cast(path(slab,'#8e9ba8'),2))
    const rear = cast(wall(-7,-7,81,15)+wall(59,-61,15,54)+wall(59,-61,30,15)+windowPane(89,-61,222)+
      wall(311,-61,34,15)+wall(331,-46,14,40)+wall(331,-7,169,15)+windowPane(500,-7,150)+
      wall(650,-7,163,15)+windowPane(813,-7,180)+wall(993,-7,94,15)+wall(-7,-7,15,634))
    // Living room
    const mats=layer(1,rect(51,78,247,261,ref('rug'),5)+rect(59,86,231,245,'none',3,'stroke="#f6eee0" stroke-width="4"')+
      rect(789,74,249,199,ref('rug'),3)+rect(513,579,99,59,ref('rug'),2))
    front+=plant(42,58,32)
    let sofa=box(19,116,82,220,25,'weave',8)+box(18,115,22,222,47,'weave',6)
    for(const y of [125,192,259]) sofa+=box(35,y,65,66,14,'weave',6,24)
    sofa+=box(19,113,83,14,45,'weave',6)+box(19,325,83,14,45,'weave',6)+
      cushion(56,155,17,'linen')+cushion(49,191,-9,'blue')+cushion(59,295,12,'linen')
    front+=cast(sofa)
    front+=cast(layer(25,circle(195,237,42,ref('ash'))+circle(195,237,39,'#e5cdb1')+
      '<g transform="translate(181 233) rotate(21)">'+rect(-10,-13,20,27,'#667985',1)+rect(-10,-14,19,26,'#fdfaf2',1)+rect(-7,-11,11,4,'#a8b8b6')+'</g>')+plant(210,247,13,26))
    front+=box(365,116,34,151,31,'ash',2,0,true)+box(376,125,7,128,26,'grey',2,31)
    front+=box(18,572,130,38,38,'ash',3,0,true)+plant(45,590,19,38)+plant(360,580,27)
    front+=layer(40,rect(90,580,26,19,ref('linen'))+rect(90,585,26,4,'#8095a5'))
    front+=layer(1,rect(330,18,54,46,'#f8f9f8',9))
    front+=box(333,11,48,17,28,'linen',4,0,true)+layer(29,rect(340,16,34,7,'#25323a',3)+circle(358,19,2,'#90caff'))
    front+=cast(wall(403,0,14,387)+wall(403,387,14,30,33)+wall(403,521,14,107,30))

    // Kitchen
    let kitchen=box(422,10,295,58,50,'linen',3)+box(658,68,59,61,50,'linen',3)
    kitchen+=layer(51,rect(453,22,58,38,'#a2afb4',5)+rect(457,25,50,32,'#d7dfe0',4)+
      circle(484,42,4,'#9babb0')+rect(478,16,5,20,ref('grey'),2)+rect(571,13,59,48,'#384149',3)+
      [586,614].map(x=>[25,48].map(y=>circle(x,y,9,'none','stroke="#93a0a9" stroke-width="1.5"')).join('')).join(''))
    kitchen+=plant(682,37,18,52)
    front+=cast(kitchen)
    let table=''
    for (const x of [515,585]) for (const y of [189,288]) {
      table+=box(x,y,39,39,24,'ash',6)+box(x,y===189?y:y+33,39,6,42,'ash',3)
    }
    table+=layer(41,rect(497,211,144,93,ref('linen'),43)+circle(565,255,16,'#c7af91')+
      circle(565,255,14,'#e5d4ba')+circle(562,250,6,'#a2b388')+circle(571,257,6,'#c28960')+circle(560,261,5,'#77926b'))
    front+=cast(table)+cast(wall(410,363,90,14,32)+wall(611,363,119,14,32))
    front+=cast(wall(723,0,14,388)+wall(723,481,14,43,32))

    // Bedroom
    let bed=box(816,17,188,216,25,'ash',5)+box(815,11,190,17,52,'ash',5)
    bed+=box(817,28,186,202,15,'linen',8,25)
    for(const x of [824,912]) bed+=box(x,34,81,49,9,'linen',8,41)
    bed+=box(817,86,187,144,7,'linen',5,40)+box(817,86,187,20,5,'weave',4,46)+
      box(816,164,188,52,5,'sage',4,47)
    bed+=layer(53,[170,174,205,209].map(y=>rect(817,y,186,1.5,'#d6e0d9')).join(''))
    front+=cast(bed)
    for(const x of [755,1018]) front+=box(x,19,43,46,33,'ash',3,0,true)+layer(53,cast(circle(x+22,43,14,ref('linen')),0))
    front+=plant(1040,115,25)
    for(let i=0;i<4;i++) front+=box(827+i*59,449,58,43,43,'linen',2,0,true)
    front+=cast(wall(723,493,357,14,32))

    // Entrance hall and bathroom
    front+=box(655,609,61,47,37,'ash',3,0,true)+plant(691,639,18,38)
    front+=cast(wall(723,621,14,66,29))
    front+=cast(box(958,515,89,150,30,'linen',5)+
      layer(31,rect(965,523,75,134,'#bed2d7',25)+rect(970,527,65,126,'#dbe6e7',23)+
        circle(1000,544,5,'#899fa8')+rect(994,516,8,21,ref('grey'),4)))
    front+=cast(box(819,512,90,42,37,'ash',3)+layer(38,rect(819,512,90,42,ref('linen'),3)+
      rect(840,516,48,33,'#c4cfd3',10)+rect(843,519,42,28,'#f6fcfd',10)+circle(865,531,3,'#9cabb2')))
    front+=wall(1073,-7,14,514,36)+wall(1053,507,14,180,28)+wall(723,673,344,14,27)+
      wall(617,663,106,14,27)+wall(403,663,105,14,27)+wall(403,613,14,64,27)+wall(-7,613,410,14,27)
    return {xy,layer,shadow,rear,mats,front}
  }

  const plans = { '3d':build(true), '2d':build(false) }

  function robot(layer, x,y) {
    return layer(1,circle(x,y,31,'#eff7ff','stroke="#1559d6" stroke-width="3"'))+
      layer(8,`<g transform="translate(${x} ${y})" filter="${ref('drop0')}">`+
        circle(0,0,24,'#263643')+circle(0,-2,23,ref('linen'))+
        path('M-21 -10Q0-2 21-10','none','stroke="#aab4bc" stroke-width="1"')+
        rect(-5,-19,10,5,'#8796a2',2)+circle(0,6,9,'#aabac7')+
        circle(0,4,8,'#1559d6')+circle(0,3,5,'#4382f5')+circle(-1,1,1,'#b8e3ff')+'</g>')
  }

  window.floorPlan = function({selected=[],view='3d',progress=0,active=false,showPath=true,showLabels=true,itinerary}={}) {
    const flat = view==='2d'
    const {xy,layer,shadow,rear,mats,front} = plans[flat?'2d':'3d']
    const frame = flat ? '-30 -82 1140 800' : '-234 -100 1304 904'
    const trace = sweep(route(itinerary),progress)
    const [x,y] = active ? trace.at(-1) : base
    const [cx,cy] = xy(x,y,5)
    let labels=''
    const floors = rooms.map(([id,name,d,material,tx,ty,w]) => {
      const chosen=selected.includes(id)
      let [lx,ly] = xy(tx,ty)
      if (Math.abs(lx-cx)<w/2+40 && Math.abs(ly-cy)<63) ly+=cy>ly?-68:68
      if (showLabels) {
        const labelWidth=w+(chosen?22:0)
        labels+=`<g data-room="${id}" cursor="pointer" transform="translate(${lx} ${ly})">`+
          rect(-labelWidth/2,-24,labelWidth,48,chosen?'#1559d6':'#ffffff',14,`filter="${ref('drop1')}"`)+
          (chosen?path(`M${-w/2+5} 0l6 6 11-13`,'none','stroke="white" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"'):'')+
          `<text x="${chosen?12:0}" y="0" text-anchor="middle" dominant-baseline="central" font-family="-apple-system, system-ui, sans-serif" font-size="23" font-weight="600" fill="${chosen?'#ffffff':'#202b39'}">${name}</text></g>`
      }
      return roomBody(d,material,id,chosen)
    }).join('')
    const tracePoints=showPath ? tracePath(trace) : ''
    const traveled = showPath && progress>0 ? layer(2,
      `<path d="${tracePoints}" fill="none" stroke="#fff" stroke-opacity=".8" stroke-linejoin="round" stroke-linecap="round" stroke-width="6"/>`+
      `<path d="${tracePoints}" fill="none" stroke="#2868df" stroke-opacity=".88" stroke-linejoin="round" stroke-linecap="round" stroke-width="3.5"/>`) : ''
    return `<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" viewBox="${frame}" aria-label="${loc('Демонстрационная карта пяти комнат')}">`+
      defs+shadow+layer(0,floors)+'<g pointer-events="none">'+rear+mats+traveled+front+
      robot(layer,x,y)+'</g>'+labels+'</svg>'
  }
})()
