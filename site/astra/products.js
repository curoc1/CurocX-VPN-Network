(() => {
  const selector = ':is(.flight-head-tools,.header-controls) > a.portfolio-entry[href="/portfoy/"]'
  let active
  function close(focus = false) {
    if (!active) return
    const {trigger, panel} = active
    active = null
    trigger.setAttribute('aria-expanded', 'false')
    panel.hidden = true
    if (focus) trigger.focus()
  }
  function attach(link) {
    if (link.nextElementSibling?.classList.contains('cx-products')) return
    const nav = document.createElement('nav')
    nav.className = 'cx-products'
    nav.setAttribute('aria-label', 'Ürünler')
    nav.innerHTML = '<button type="button" aria-expanded="false">Ürünler<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg></button>' +
      '<div hidden><a href="/curofs/"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 8V5h7l3 3h10v12H2zM2 11h20"/></svg><span>CuroFS<small>SFTP sürücülerini yönet</small></span></a>' +
      '<a href="/CurocxNetwork/"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><ellipse cx="12" cy="12" rx="4" ry="10"/><path d="M2 12h20"/></svg><span>CurocX Network<small>Ağ trafiğini izle ve VPN’i yönet</small></span></a></div>'
    const trigger = nav.querySelector('button')
    const panel = nav.querySelector('div')
    function open() {
      close()
      active = {nav, trigger, panel}
      trigger.setAttribute('aria-expanded','true')
      panel.hidden = false
      panel.style.transform = ''
      const rect = panel.getBoundingClientRect()
      const delta = Math.max(12-rect.left, Math.min(0,innerWidth-12-rect.right))
      panel.style.transform = 'translateX('+delta+'px)'
    }
    trigger.onclick = () => panel.hidden ? open() : close()
    nav.addEventListener('keydown', e => {
      if(e.key === 'Escape') { e.stopPropagation(); close(true) }
      if(e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        e.stopPropagation()
        if(panel.hidden) open()
        const entries = Array.from(panel.children)
        const i = entries.indexOf(document.activeElement)
        entries[e.key === 'ArrowDown' ? (i+1)%2 : (i===1 ? 0 : 1)].focus()
      }
    })
    link.after(nav)
  }
  function refresh() {
    if(active && !active.nav.isConnected) close()
    document.querySelectorAll(selector).forEach(attach)
  }
  document.addEventListener('pointerdown', e => {
    if(active && !active.nav.contains(e.target)) close()
  },true)
  document.addEventListener('focusin', e => {
    if(active && !active.nav.contains(e.target)) close()
  })
  window.addEventListener('resize',()=>close())
  window.addEventListener('pageshow',()=>close())
  const root = document.getElementById('root')
  if(!root) return
  new MutationObserver(changes => {
    if(changes.some(c => Array.from(c.addedNodes).some(n => n.nodeType===1 &&
       (n.matches(selector) || n.querySelector(selector))))) refresh()
  }).observe(root,{childList:true,subtree:true})
  refresh()
})()
