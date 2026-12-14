/* Furniture placed by the owner. All dimensions are in map cells. */
(() => {
  'use strict'
  // One cell is 5 cm. Never take labels or styling from input data.
  const sizes={sofa:[40,18],bed:[34,42],table:[38,30],desk:[28,22],rug:[42,30]}
  const tones={
    linen:['#fffffc','#e4e6df','#bbc3c2'],sage:['#c4d6ca','#92afa8','#627f7c'],
    blue:['#b8cede','#83a1b9','#586f86'],clay:['#edc3a5','#cca184','#ad8068'],
    oak:['#f3dec2','#d9b795','#aa8464'],slate:['#7c909c','#495f72','#344656'],
    cream:['#f9f2df','#e3d3bd','#b8a78d']
  }
  const n=x=>Math.round(x*1000)/1000
  const ink=c=>c[0]==='#'||c==='none'?c:`url(#orb-fur-${c})`
  const group=(t,body)=>`<g transform="${t}">${body}</g>`
  const rect=(x,y,w,h,r,c,extra='')=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${ink(c)}" ${extra}/>`
  const circle=(x,y,r,c)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${ink(c)}"/>`
  const path=(d,c,extra='')=>`<path d="${d}" fill="${ink(c)}" ${extra}/>`
  const thread=(d,c='#fff',w=.18)=>path(d,'none',`stroke="${c}" stroke-opacity=".68" stroke-width="${w}"`)
  const pattern=(name,w,h,body)=>`<pattern id="orb-fur-${name}" patternUnits="userSpaceOnUse" width="${w}" height="${h}">${body}</pattern>`
  const edge='stroke="#304552" stroke-opacity=".18" stroke-width=".23"'
  const defs=Object.entries(tones).map(([name,[a,b]])=>
    `<linearGradient id="orb-fur-${name}" x2=".24" y2="1"><stop stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient>`).join('')+
    pattern('grain',18,6,thread('M0 1Q4 .4 9 1T18 1M2 4Q6 3.2 12 4T18 4','#b88865',.13)+thread('M0 2H7M9 5H17'))+
    pattern('stitch',2,2,thread('M0 0H2M0 1H2M0 0V2','#fff',.14)+thread('M1 0V2','#718e92',.095))+
    pattern('diamonds',6,6,path('M3 0L6 3 3 6 0 3Z','#af9c86','opacity=".34"')+path('M3 1L5 3 3 5 1 3Z','#f3e7d4'))

  const cushion=(x,y,angle,c,scale=1)=>group(`translate(${x} ${y}) rotate(${angle}) scale(${scale})`,
    rect(-2.95,-2.3,6.1,5.9,1.3,'#334453','opacity=".19"')+
    path('M-3-3Q0-2.65 3-3Q2.7-1 3 3Q0 2.7-3 3Q-2.6 0-3-3Z',c,edge)+
    thread('M-2.4 1.6Q-2.2 0-2.45-2.45Q0-2.25 2.4-2.45M-2.2-2.2L-1.6-1.7M2.4 2.4L1.7 1.8'))

  const vase=(x,y,scale)=>group(`translate(${x} ${y}) scale(${scale})`,
    circle(.3,.55,2,'#ac8f71')+circle(0,0,1.9,'linen')+circle(0,0,1.4,'#738e82')+
    ['#587e70','#839c72','#496e60','#91aa8d','#648878','#bdd0a8','#8ca790'].map((c,i)=>
      group(`rotate(${131*i}) scale(${i<4?1:.72})`,path('M0 0Q-1.8-2 0-3.8Q1.75-2 0 0',c)+thread('M0 0L0-2.8','#d0dfbd',.14))).join('')+
    circle(.15,-.1,.69,'#faf1d8')+circle(-1.3,.3,.49,'#f3c096'))

  function model(kind,vx,vy){
    const shift=(z,body)=>z&&(vx||vy)?group(`translate(${n(vx*z)} ${n(vy*z)})`,body):body
    const shade=(x,y,w,h,r)=>rect(x+.45,y+.85,w,h,r,'#334254','opacity=".13"')+
      rect(x+.14,y+.36,w,h,r,'#334254','opacity=".11"')
    // At height z each side ends at the same point as the top face.
    function box(x,y,w,h,r,c,z,depth,texture=''){
      let sides=''
      if((vx||vy)&&depth){
        const dx=n(vx*depth),dy=n(vy*depth)
        const side=tones[c][2],X=vx<0?x+w:x,Y=vy<0?y+h:y
        sides=shift(z-depth,rect(x,y,w,h,r,side)+
          path(`M${X} ${y+r}v${n(h-2*r)}l${dx} ${dy}v${n(2*r-h)}Z`,side)+
          path(`M${x+r} ${Y}h${n(w-2*r)}l${dx} ${dy}h${n(2*r-w)}Z`,side)+
          path(`M${X} ${y+r}v${n(h-2*r)}l${dx} ${dy}v${n(2*r-h)}Z`,'#1b2b3c','opacity=".19"')+
          rect(n(dx/2+x),n(dy/2+y),w,h,r,side))
      }
      return sides+shift(z,rect(x,y,w,h,r,c,edge)+(texture?rect(x,y,w,h,r,texture,'opacity=".51"'):''))
    }

    if(kind==='rug')return shade(1,0,40,30,.6)+rect(1,0,40,30,.6,'cream',edge)+
      rect(3,2,36,26,.3,'diamonds')+rect(2,1,38,28,.5,'none','stroke="#967f69" stroke-width=".46"')+
      rect(3,2,36,26,.3,'none','stroke="#698b89" stroke-width=".6"')+
      path('M.5 .4V29.6M41.5 .4V29.6','none','stroke="#e9ddc9" stroke-width="1" stroke-dasharray=".46 .39"')

    if(kind==='sofa'){
      let seats=''
      for(const x of [3.4,14.55,25.7])seats+=box(x,3.8,10.9,13.4,1.15,'blue',2.45,.75,'stitch')+
        shift(2.45,thread(`M${x+.65} 6v9.4q0 1 1 1h7.6q1 0 1-1V6`))
      return shade(0,0,40,18,2)+box(0,0,40,18,2,'blue',1.7,1.7)+seats+
        box(.2,0,39.6,4.7,1.5,'blue',4.4,2.7,'stitch')+
        box(0,2.6,3.5,15,1.2,'blue',3.5,1.8)+box(36.5,2.6,3.5,15,1.2,'blue',3.5,1.8)+
        shift(4.5,thread('M14 0.3V4.4M26 0.3V4.4')+cushion(7.5,6.4,-12,'linen',1.1)+
          cushion(12.2,7.2,9,'sage',.86)+cushion(32.4,6.9,16,'clay',1.06))
    }
    if(kind==='bed')return shade(0,0,34,42,1.5)+box(0,0,34,42,1.5,'oak',1.2,1.2)+
      box(.6,1.7,32.8,39.5,1.6,'linen',2.4,1.2)+box(0,0,34,2.3,.7,'sage',4.7,3.5)+
      shift(3.1,group('translate(8 5) scale(2.13 1.28)',cushion(.45,.95,-3,'linen'))+
        group('translate(25 6.2) scale(2.13 1.28)',cushion(0,0,3,'linen')))+
      box(.45,11,33.1,30.6,1.5,'linen',3.25,.85)+box(.45,10.6,33.1,4.4,1,'sage',3.72,.47,'stitch')+
      shift(3.4,thread('M2 15Q4 17 2 24M29 15Q26 19 30 25M9 15Q9 18 11 19','#c4cdc8',.34))+
      box(.3,28,33.4,9.3,.55,'sage',3.75,.5,'stitch')+
      shift(3.75,thread('M.6 29H33.4M.6 30H33.4M.6 35.2H33.4M.6 36.2H33.4','#f4f3e7',.36))

    if(kind==='table'){
      let chairs=''
      for(const x of [6,23])for(const y of [0,21]){
        chairs+=shade(x,y,9,9,2)+box(x,y,9,9,2,'sage',1.7,1.7,'stitch')+
          box(x,y===0?0:28,9,2,.8,'oak',3.7,2)
      }
      return chairs+shade(0,6,38,18,8)+box(0,6,38,18,8,'oak',3.6,.95,'grain')+
        shift(3.6,rect(15.7,6,6.6,18,.2,'linen')+rect(15.7,6,6.6,18,.2,'stitch')+
          circle(19,15,3.7,'cream')+vase(19,15,1.12))
    }

    return shade(0,0,28,14,1)+box(0,0,28,14,1,'oak',3.2,.95,'grain')+
      shift(3.2,rect(10.3,2,7.4,3.7,.6,'slate')+rect(5.5,2.3,17,1.65,.42,'#263d50')+
        thread('M6 3.5H22','#a7c7d7',.34)+rect(8.7,7.7,10.5,3.7,.55,'linen',edge)+
        thread('M9.3 8.6H18.6M9.3 9.5H18.6M9.3 10.4H18.6','#a2b3ba',.4)+
        rect(20.3,8.2,2.2,3.1,1,'linen',edge)+rect(1.6,7,5.3,6,.45,'blue',edge)+
        thread('M2.5 7.3V12.7')+vase(24.75,3.9,.8))+
      shade(9,13.4,10,8.6,2)+box(9,13.4,10,8.6,2,'slate',2,1.9,'stitch')+
      box(9,19.5,10,2.5,1,'slate',3.7,1.7)
  }
  window.drawFurniture=(items,raised=false,angle=0)=>{
    if(!Array.isArray(items)||!items.length||items.length>32||
        typeof raised!=='boolean'||!Number.isFinite(angle))return ''
    const camera=(angle%360+(raised?22:0))*Math.PI/180
    const list=[],templates=new Map()
    let symbols=''
    for(let i=0;i<items.length;i++){
      const item=items[i]
      if(!item||typeof item!=='object'||Array.isArray(item))return ''
      const {kind,x,y,w,h,angle:turn}=item
      if(typeof kind!=='string'||!Object.hasOwn(sizes,kind)||
          ![x,y].every(v=>Number.isFinite(v)&&v>=0&&v<=1024)||
          ![w,h].every(v=>Number.isFinite(v)&&v>=1&&v<=1024)||
          ![0,90,180,270].includes(turn))return ''
      const [width,height]=sizes[kind],sx=w/width,sy=h/height
      // Inverse rotation expresses the screen vertical in the item's local coordinates.
      const rotation=camera+turn*Math.PI/180,lift=raised ? .9*Math.min(1,sx,sy) : 0
      const vx=n(-Math.sin(rotation)*lift/sx),vy=n(-Math.cos(rotation)*lift/sy)
      const key=`${kind}:${vx}:${vy}`
      if(!templates.has(key)){
        const id='orb-fur-model-'+templates.size
        templates.set(key,id)
        symbols+=`<g id="${id}">${model(kind,vx,vy)}</g>`
      }
      const transform=`translate(${n(x)} ${n(y)}) rotate(${turn}) scale(${sx} ${sy}) translate(${-width/2} ${-height/2})`
      const depth=kind==='rug'?-2048:x*Math.sin(camera)+y*Math.cos(camera)
      list.push({depth,body:group(transform,`<use href="#${templates.get(key)}"/>`)})
    }
    const shapes=list.sort((a,b)=>a.depth-b.depth).map(item=>item.body).join('')
    return `<g pointer-events="none" stroke-linejoin="round"><defs>${defs}${symbols}</defs>${shapes}</g>`
  }
})()
