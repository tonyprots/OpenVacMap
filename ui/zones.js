'use strict'
// Edit only zone. Other rectangles retain their selection order.
let fixedZones=[], activeZoneIndex=0, zoneGroups=[]
function selectedZones(){
  const result=fixedZones.map(r=>r.slice())
  if(zone)result.splice(activeZoneIndex,0,zone.slice())
  return result
}
function resetZones(forget=false){
  zone=null;fixedZones=[];activeZoneIndex=0
  if(forget)zoneGroups=[]
}
function zoneRequest(){
  const zones=selectedZones()
  return zones.length===1?{zone:zones[0],mapId:frame.mapId}:{zones,mapId:frame.mapId}
}
function sameZoneMap(a,b){
  // Match the driver's Grid. The route and robot position can change.
  return a?.scene && b?.scene && a.floor===b.floor && /^[a-f0-9]{32}$/.test(a.layoutId) &&
    a.layoutId===b.layoutId && a.scene.cells===b.scene.cells &&
    ['width','height','walls','forbidden','dry'].every(k=>JSON.stringify(a.scene[k])===JSON.stringify(b.scene[k]))
}
function refreshZones(previous,next){
  const selection=zone||fixedZones.length
  const forget=zoneGroups.length&&!sameZoneMap(previous,next)
  if(selection||forget){
    resetZones(forget)
    revision++
    if(next)say(forget?loc('План изменился. Группы зон сброшены.'):loc('Карта обновлена. Выделите зону заново.'))
  }
}
function editZoneAt(rectangles,index){
  activeZoneIndex=index
  fixedZones=rectangles.map(r=>r.slice())
  zone=fixedZones.splice(index,1)[0]||null
}
function pickZoneOnMap(e){
  if(!fixedZones.length||!canZone()||e.altKey)return
  const matrix=mapToScreen()
  if(!matrix)return
  const {x,y}=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse())
  // When zones overlap, choose the center closest to the click.
  let best=-1,distance=Infinity
  selectedZones().forEach(([l,t,r,b],i)=>{
    if(x<l||x>r||y<t||y>b)return
    const d=Math.hypot((l+r)/2-x,(t+b)/2-y)
    if(d<distance){best=i;distance=d}
  })
  if(best>=0&&best!==activeZoneIndex)void handle('zones:'+best)
}
function zoneControls(){
  const rectangles=selectedZones()
  const groups=btn('zones:groups',loc('Группы зон'),'layers','textbtn')
  if(!rectangles.length)return '<p class="hint">'+loc('На карте потяните по диагонали. Минимальная зона — 50 × 50 см.')+'</p>'+
    (zoneGroups.length?'<div class="zone-tools">'+groups+'</div>':'')
  const numbers=rectangles.length>1||!zone?'<div class="zone-tabs">'+rectangles.map((r,i)=>
    btn('zones:'+i,String(i+1),'','tool',false,'title="'+zoneSize(r)+'" aria-label="'+loc('Зона')+' '+(i+1)+'" aria-pressed="'+(i===activeZoneIndex)+'"')).join('')+
    (zone?tool('zones:remove','trash',loc('Удалить зону')):'')+'</div>':''
  const details=zone?'<div class="zone-info">'+icon('area')+'<strong>'+zoneSize(zone)+'</strong>'+
    btn('clearZone',loc('Сбросить'),'','textbtn')+'</div>':'<p class="hint">'+
    loc('Выделите следующую зону на карте или выберите номер, чтобы вернуться.')+'</p>'
  const actions=(rectangles.length<4&&zone?btn('zones:add',loc('Добавить зону'),'plus','textbtn'):'')+
    (zone||zoneGroups.length?groups:'')+(!zone?btn('clearZone',loc('Сбросить'),'','textbtn'):'')
  return numbers+details+'<div class="zone-tools">'+actions+'</div>'+
    (zone&&!fixedZones.length?btn('goTo',loc('Поехать в центр без уборки'),'locate','textbtn',unavailable()||!['idle','charging'].includes(state.state)):'')
}
function zoneGroupDialog(){
  const entries=zoneGroups.map(({name,rectangles,count},i)=>
    '<div class="preset-line">'+btn('zones:use'+i,'<span dir="auto">'+esc(name)+'</span><small class="after">'+
    icon('area',16)+' '+rectangles.length+' · '+count+'×</small>','','row')+
    tool('zones:delete'+i,'trash',loc('Удалить группу')+' · '+esc(name))+'</div>').join('')
  const form=!zone?'<p>'+loc('Выберите зону на карте для новой группы.')+'</p>':
    zoneGroups.length>=12?'<p>'+loc('Сохранено 12 групп. Чтобы добавить новую, удалите одну из них.')+'</p>':
    '<label>'+loc('Название группы')+'<input type="text" id="zone-name" dir="auto" maxlength="32" autocomplete="off" autocorrect="off" spellcheck="false"></label>'+
    '<p role="alert" class="error" id="zone-error" hidden></p>'+
    btn('zones:save',loc('Сохранить группу'),'check','primary')
  dialog(loc('Группы зон'),'<div id="zone-groups" class="profile-editor"><p>'+
    loc('Группы доступны до выхода из сеанса или смены карты. Выбор группы не запускает уборку.')+'</p>'+
    entries+form+'</div>')
  const field=$('#zone-name')
  if(field)field.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();void handle('zones:save')}})
}
function zoneAction(key){
  if(scope!=='zone'||!canZone()||editor||drag)return
  const rectangles=selectedZones()
  if(key==='groups')return zoneGroupDialog()
  if(key==='add'&&zone&&rectangles.length<4)editZoneAt(rectangles,rectangles.length)
  else if(/^[0-3]$/.test(key)&&rectangles[+key])editZoneAt(rectangles,+key)
  else if(key==='remove'&&zone&&fixedZones.length)editZoneAt(fixedZones,Math.min(activeZoneIndex,fixedZones.length-1))
  else if(modal.open&&$('#zone-groups')){
    if(key==='save'&&zone&&$('#zone-name')&&zoneGroups.length<12){
      const name=clean($('#zone-name').value).trim().normalize('NFC')
      if(!name||name.length>32||zoneGroups.some(group=>group.name.toLowerCase()===name.toLowerCase())){
        $('#zone-error').textContent=loc('Укажите другое название.')
        $('#zone-error').hidden=false
        $('#zone-name').focus()
        return
      }
      zoneGroups.push({name,rectangles,count:passes})
      cancel()
      say(loc('Группа сохранена до конца сеанса.'))
      return
    }
    const match=/^(use|delete)(\d{1,2})$/.exec(key)
    if(!match||!zoneGroups[+match[2]])return
    const index=+match[2]
    if(match[1]==='delete'){
      zoneGroups.splice(index,1)
      if(!zoneGroups.length&&!zone){cancel();draw();return}
      return zoneGroupDialog()
    }
    const group=zoneGroups[index]
    editZoneAt(group.rectangles,0)
    passes=group.count
    cancel()
  }else return
  revision++
  draw()
}
