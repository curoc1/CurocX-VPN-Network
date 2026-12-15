const zoom = document.querySelector('#zoom')
const picture = zoom.querySelector('img')
const dialog = document.querySelector('dialog')
const tabs = document.querySelectorAll('[data-view]')
for(const button of tabs) button.onclick = () => {
  for(const tab of tabs) tab.setAttribute('aria-pressed',String(tab===button))
  picture.src = zoom.href = button.dataset.view+'.png'
  picture.alt = button.dataset.view==='tools' ? 'CurocX Network araçları' : 'CurocX bağlantı haritası ve trafik grafiği'
}
zoom.onclick = event => {
  if(!dialog.showModal || event.ctrlKey || event.metaKey) return
  event.preventDefault()
  const image = dialog.querySelector('img')
  image.src = picture.src
  image.alt = picture.alt
  dialog.showModal()
}
dialog.onclick = event => {if(event.target.tagName!=='IMG') dialog.close()}

const swatches=document.querySelectorAll('[data-color]')
const trigger=document.querySelector('#theme')
const options=document.querySelector('#themeOptions')
function toggleTheme(open){
 options.hidden=!open
 trigger.setAttribute('aria-expanded',String(open))
}
function applyLogo(button){
 for(const el of swatches)el.setAttribute('aria-pressed',String(el===button))
 const color=button.dataset.color
 for(const img of document.querySelectorAll('.word'))img.src='brand/'+color+'.svg?v=135'
 const accent=getComputedStyle(button).getPropertyValue('--swatch')
 document.documentElement.style.setProperty('--accent',accent)
 trigger.style.setProperty('--swatch',accent)
 trigger.setAttribute('title','Tema · '+button.textContent)
}
trigger.onclick=()=>toggleTheme(options.hidden)
document.addEventListener('click',e=>{if(!e.target.closest('#logo'))toggleTheme(false)})
document.addEventListener('focusin',e=>{if(!e.target.closest('#logo'))toggleTheme(false)})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!options.hidden){toggleTheme(false);trigger.focus()}
})
for(const button of swatches)button.onclick=()=>{
 applyLogo(button)
 toggleTheme(false)
 trigger.focus()
 try{localStorage.setItem('curocx.network.logo',button.dataset.color)}catch{}
}
let saved
try{saved=localStorage.getItem('curocx.network.logo')}catch{}
applyLogo(Array.from(swatches).find(b=>b.dataset.color===saved)||swatches[0])
