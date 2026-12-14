'use strict'
// Strings ship in the signed bundle. Home, room, preset and routine names
// are user data and never go into the translation dictionary.
const languages={ru:'Русский',en:'English','zh-Hans':'简体中文',es:'Español',fr:'Français',
  de:'Deutsch','pt-BR':'Português (Brasil)',hi:'हिन्दी',ar:'العربية',ja:'日本語',id:'Bahasa Indonesia',bn:'বাংলা'}
const languageNames={ru:'Язык',en:'Language','zh-Hans':'语言',es:'Idioma',fr:'Langue',de:'Sprache',
  'pt-BR':'Idioma',hi:'भाषा',ar:'اللغة',ja:'言語',id:'Bahasa',bn:'ভাষা'}
let language='ru'
const redrawLabels=[]
function onLanguage(refresh){
  redrawLabels.push(refresh)
  refresh()
}
function localizedTable(make){
  const result=make()
  redrawLabels.push(()=>Object.assign(result,make()))
  return result
}
function loc(key){
  if(language==='ru'||typeof key!=='string')return key
  const table=translations[language]
  return Object.hasOwn(table,key)?table[key]:key
}
function commandText(key){
  const table=commandTranslations[language]
  return table&&Object.hasOwn(table,key)?table[key]:loc(key)
}
function deviceText(source){
  if(language==='ru'||typeof source!=='string'||!/[А-Яа-яЁё]/.test(source))return source
  const value=source.trim()
  const label=commandText(value)
  if(label!==value)return label
  const parts=value.split(' · ')
  if(parts.length>1)return parts.map(deviceText).join(' · ')
  const numbered=/^(\d+\. )(.+)$/.exec(value)
  if(numbered)return numbered[1]+deviceText(numbered[2])
  // RPC only accepts numeric substitutions in these fields.
  for(const [key,re] of [
    ['Комната {0}',/^Комната (\d+)$/],['Карта №{0}',/^Карта №(\d+)$/],
    ['Задание {0}',/^Задание (\d+)$/],['Сценарий {0}, комнаты',/^Сценарий (\d+), комнаты$/],
    ['{0} мин',/^(\d+) мин$/],['{0} × {1} ячеек',/^(\d+) × (\d+) ячеек$/]
  ]){
    const args=value.match(re)
    if(args)return loc(key).replace(/\{(\d+)\}/g,(_,n)=>args[Number(n)+1])
  }
  return value
}
function languageSelector(){
  const options=Object.entries(languages).map(([code,title])=>
    '<option lang="'+code+'" value="'+code+'"'+(code===language?' selected':'')+'>'+title+'</option>')
  return '<label class="language-picker"><span>'+languageNames[language]+'</span><select data-language dir="auto">'+options.join('')+'</select></label>'
}
function applyLanguage(code){
  if(!Object.hasOwn(languages,code))return
  language=code
  document.documentElement.lang=code
  document.documentElement.dir=code==='ar'?'rtl':'ltr'
  document.title=loc('OpenVacMap')+' · Roborock'
  for(const refresh of redrawLabels)refresh()
  if(state?.hardware?.generatedRooms){
    for(const r of state.rooms)if(state.hardware.generatedRooms.includes(r.id))r.name=loc('Комната')+' '+r.id
  }
  if(demo){
    const original=createDemo().status.rooms
    for(const room of state.rooms)room.name=original.find(x=>x.id===room.id)?.name||room.name
  }
  say('')
  draw()
}
async function setLanguage(value){
  if(value!==undefined&&!Object.hasOwn(languages,value))return
  if(!bridge)return applyLanguage(value||'en')
  try{
    const reply=await bridge.postMessage(value===undefined?{op:'language'}:{op:'language',value})
    if(reply?.ok===true&&Object.hasOwn(languages,reply.language))return applyLanguage(reply.language)
  }catch{}
  // Keep the current language and session if the bridge fails.
  draw()
}
document.addEventListener('change',event=>{
  if(!event.target.matches('select[data-language]'))return
  event.target.disabled=true
  void setLanguage(event.target.value)
})
