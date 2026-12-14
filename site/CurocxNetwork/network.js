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
