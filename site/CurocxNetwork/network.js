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
const download=document.querySelector('#svgDownload')
function applyLogo(button){
 for(const el of swatches) el.setAttribute('aria-pressed',String(el===button))
 const color=button.dataset.color
 const url='brand/'+color+'.svg'
 for(const img of document.querySelectorAll('.word')) img.src=url
 download.href=url
 download.download='CurocX-'+color+'.svg'
 download.querySelector('span').textContent=button.getAttribute('aria-label')+' SVG indir'
}
for(const button of swatches) button.onclick=()=>{
 applyLogo(button)
 try {localStorage.setItem('curocx.network.logo',button.dataset.color)} catch {}
}
try {
 const selected=Array.from(swatches).find(b=>b.dataset.color===localStorage.getItem('curocx.network.logo'))
 if(selected)applyLogo(selected)
} catch {}
