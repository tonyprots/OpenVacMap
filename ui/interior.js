'use strict'
// Keep annotations in UI memory. Never send them through the native bridge.
const furnishings=localizedTable(()=>({
  sofa:[loc('Диван'),'sofa',40,18],bed:[loc('Кровать'),'bed',34,42],table:[loc('Стол'),'cup',38,30],
  desk:[loc('Письменный стол'),'desk',28,22],rug:[loc('Ковёр'),'rug',42,30]
}))
const finishes=localizedTable(()=>({oak:loc('Дерево'),tile:loc('Плитка'),fabric:loc('Ковролин'),plain:loc('Без отделки')}))
let decor=null, editor=null, showDecor=true, showCarpet=true
function clearInterior(){
  editor=decor=null
  showDecor=showCarpet=true
}
function currentLayout(){
  if(!frame?.scene||!frame.layoutId||frame.floor!==state.floor)return null
  return decor?.id===frame.layoutId?decor:null
}
function canDecorate(){
  return live&&!!frame?.scene&&!!frame.layoutId&&!unavailable()&&
    frame.floor===state.floor&&['idle','charging'].includes(state.state)
}
function startEditor(){
  if(!canDecorate())return
  if(modal.open)cancel()
  stopFollowing()
  focusMap=false
  const draft=currentLayout()||{id:frame.layoutId,materials:{},items:[]}
  editor={draft,history:[],tool:'oak',selected:-1}
  draw()
  $('#panel').scrollTop=0
}
function endEditor(save){
  if(save&&editor){
    decor=editor.draft
    showDecor=true
  }
  editor=null
  draw()
  $('#panel')?.scrollTo(0,0)
}
function commitEdit(next){
  const {history,draft}=editor
  history.push(draft)
  if(history.length>40)history.shift()
  editor.draft=next
}
function sized(item,scale){
  const spec=furnishings[item.kind]
  const cells=side=>2*Math.round(side*scale/20)
  return {...item,scale,w:cells(spec[2]),h:cells(spec[3])}
}
function editTool(key){
  if(!editor)return
  const {draft,history,selected}=editor
  const active=draft.items[selected]
  if(key==='done'||key==='cancel')return endEditor(key==='done')
  if(key==='undo'&&history.length){
    editor.draft=history.pop()
    editor.selected=-1
  }else if(['turn','larger','smaller'].includes(key)&&active){
    const changed=key==='turn'?{...active,angle:(active.angle+90)%360}:
      sized(active,active.scale+(key==='larger'?1:-1))
    if(changed.scale<4||changed.scale>16)return
    if(!window.fitsOnFloor(frame.scene,changed))return say(loc('Предмет выйдет за границы комнаты. Сдвиньте его от стены.'))
    commitEdit({...draft,items:draft.items.map((f,i)=>i===selected?changed:f)})
  }else if(key==='remove'&&active){
    commitEdit({...draft,items:draft.items.filter((_,i)=>i!==selected)})
    editor.selected=-1
  }else if(Object.hasOwn(finishes,key)||Object.hasOwn(furnishings,key)||key==='move'){
    editor.tool=key;editor.selected=-1
  }
  draw()
}
function placeObject(e){
  const matrix=mapToScreen()
  if(!editor||!matrix)return
  if(!canDecorate())return say(loc('Жду ответа от робота. Расстановка осталась на плане.'))
  const point=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse())
  const x=Math.round(point.x),y=Math.round(point.y)
  const {tool:key,draft,selected}=editor
  if(Object.hasOwn(finishes,key)){
    const id=Number(e.target.closest('[data-room]')?.dataset.room)
    if(!state.rooms.some(r=>r.id===id))return say(loc('Нажмите на пол в комнате с названием.'))
    const materials={...draft.materials}
    if(key==='plain')delete materials[id]
    else materials[id]=key
    commitEdit({...draft,materials})
  }else{
    if(key==='move'){
      const hit=draft.items.findLastIndex(f=>{
        const turn=f.angle%180
        return Math.abs(x-f.x)<=(turn?f.h:f.w)/2&&Math.abs(y-f.y)<=(turn?f.w:f.h)/2
      })
      if(hit>=0){editor.selected=hit;return draw()}
      if(selected<0)return say(loc('Сначала выберите предмет на карте.'))
    }else if(draft.items.length>=32)return say(loc('На плане уже 32 предмета.'))
    const movingItem=key==='move'
    let item=movingItem?{...draft.items[selected],x,y}:sized({kind:key,x,y,angle:0},10)
    while(!movingItem&&item.scale>4&&!window.fitsOnFloor(frame.scene,item)){
      item=sized(item,item.scale-1)
    }
    if(!window.fitsOnFloor(frame.scene,item))return say(loc('Здесь мало места. Выберите точку подальше от стены.'))
    const items=[...draft.items]
    editor.selected=movingItem?selected:items.length
    items[editor.selected]=item
    editor.tool='move'
    commitEdit({...draft,items})
  }
  draw()
}
function editorPanel(){
  const {tool:key,selected,history,draft}=editor
  const item=draft.items[selected]
  const choice=(k,title,symbol='')=>btn('edit:'+k,title,symbol,'',false,`aria-pressed="${key===k}"`)
  const tip=Object.hasOwn(finishes,key)?loc('Выберите покрытие и нажмите на комнату.'):
    key!=='move'?loc('Нажмите на пол там, где будет центр предмета.'):
    item?loc('Нажмите на свободное место, чтобы передвинуть предмет.'):loc('Выберите предмет на плане.')
  return `<aside aria-label="${loc('Обстановка')}" id="panel" class="surface studio">
    <div class="section-title"><h2>${loc('Обстановка')}</h2>${tool('edit:cancel','close',loc('Отменить изменения'))}</div>
    <p>${loc('Разметка видна до выхода из сеанса. На уборку она не влияет.')}</p>
    <section class="group"><h3>${loc('Покрытие пола')}</h3><div class="palette finishes">${
      Object.entries(finishes).map(([k,label])=>choice(k,'<i aria-hidden="true" class="swatch '+k+'"></i>'+label)).join('')
    }</div></section>
    <section class="group"><h3>${loc('Предметы')}</h3><div class="palette">${
      Object.entries(furnishings).map(([k,[name,sym]])=>choice(k,name,sym)).join('')+choice('move',loc('Выбрать'),'locate')
    }</div></section>
    ${item?`<div class="section-title"><div class="item-size"><strong>${furnishings[item.kind][0]}</strong><small>${item.w*5} × ${item.h*5} ${loc('см')}</small></div>
      <div class="tools">${tool('edit:smaller','minus',loc('Уменьшить предмет'),item.scale<=4)+tool('edit:larger','plus',loc('Увеличить предмет'),item.scale>=16)+
      tool('edit:turn','rotate',loc('Повернуть предмет на 90°'))+tool('edit:remove','trash',loc('Убрать предмет'))}</div></div>`:''}
    <p role="status">${tip}</p>
    <div class="actions">${btn('edit:undo',loc('Шаг назад'),'undo','soft',!history.length)}${btn('edit:done',loc('Готово'),'check','primary')}</div>
  </aside>`
}
