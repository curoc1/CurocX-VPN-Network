import {useEffect,useState,useSyncExternalStore} from 'react'
import {Palette,Monitor,ChevronDown} from 'lucide-react'
import './Desktop.css'

const themes=[
 ['orbit','Yörünge','#5be6ea','#ac9bff','#112344','#070b15'],
 ['iris','Menekşe','#d1abff','#ff9fc4','#352354','#120e20'],
 ['lagoon','Lagün','#66f3c1','#88caff','#094341','#051515'],
 ['ember','Kehribar turuncusu','#ffbd76','#ff91af','#492939','#1b1116'],
 ['ice','Buz mavisi','#b7deff','#73eeff','#1e384d','#0d1722'],
 ['mono','Grafit','#f9fafb','#b8c2d8','#303844','#101216']
]
function subscribeTheme(notify:()=>void){
 window.addEventListener('studio-theme-change',notify)
 window.addEventListener('storage',notify)
 return ()=>{window.removeEventListener('studio-theme-change',notify);window.removeEventListener('storage',notify)}
}
function currentTheme(){
 return themes.find(t=>t[0]===localStorage.getItem('studio-theme'))||themes[0]
}
export function Wordmark(){
 const theme=useSyncExternalStore(subscribeTheme,currentTheme)
 return <img src={'/brand/'+theme[0]+'.svg'} alt="CurocX" width="544" height="102"/>
}
export function ThemePicker(){
 const choice=useSyncExternalStore(subscribeTheme,currentTheme)
 function choose(t:string[]){
  localStorage.setItem('studio-theme',t[0])
  window.dispatchEvent(new Event('studio-theme-change'))
 }
 useEffect(()=>{
  const root=document.documentElement
  root.dataset.theme=choice[0]
  ;['--cyan','--violet','--glow','--surface'].forEach((key,i)=>root.style.setProperty(key,choice[i+2]))

 },[choice])
 return <label className="themeControl" title={'Tema · '+choice[1]}><Palette size={17}/>
 <select aria-label="Tema" value={choice[0]} onChange={e=>choose(themes[e.target.selectedIndex])}>
 {themes.map(t=><option key={t[0]} value={t[0]}>{t[1]}</option>)}</select></label>
}

type Status={adapter:boolean,tunnel:string,controller:string,observer:string,handshake:number|null}
const label=(v:string)=>({running:'Çalışıyor',stopped:'Durdu',missing:'Kurulu değil'}[v]||'Bilinmiyor')
export function DesktopStatus(){
 const [info,update]=useState<Status|null>()
 useEffect(()=>{
  const c=new AbortController()
  async function refresh(){
   try{
    const r=await fetch('/api/client',{signal:c.signal,cache:'no-store'})
    if(!r.ok)throw Error()
    update(await r.json())
   }catch{if(!c.signal.aborted)update(null)}
  }
  refresh()
  const t=setInterval(refresh,10000)
  return ()=>{clearInterval(t);c.abort()}
 },[])
 function report(){
  if(!info)return
  const safe=(s:string)=>['running','missing','stopped'].includes(s)?s:'unknown'
  const data={version:'1.3.2',adapter:info.adapter===true,tunnel:safe(info.tunnel),controller:safe(info.controller),observer:safe(info.observer),handshakeSeconds:typeof info.handshake==='number'?info.handshake:null}
  const link=document.createElement('a')
  link.download='CurocX-durum.json'
  link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),3000)
 }
 const active=info?.adapter&&info.tunnel==='running'
 const recent=active&&info.handshake!==null&&info.handshake<180
 return <details open className="desktopInfo">
 <summary><Monitor size={19}/><span>CurocX VPN Client<strong>{!info?(info===null?'Durum alınamadı':'Kontrol ediliyor…'):recent?'WireGuard · Yakın zamanda yanıt aldı':active?'Tünel açık · Yanıt doğrulanmadı':!info.adapter&&['stopped','missing'].includes(info.tunnel)?'WireGuard tüneli kapalı':'Tünel durumu belirsiz'}</strong></span><ChevronDown size={16}/></summary>
 {info&&<dl>{[['WireGuard hizmeti',label(info.tunnel)],['Tünel adaptörü',info.adapter?'Açık':'Kapalı'],['Son el sıkışma',info.handshake===null?'Bilinmiyor':info.handshake+' sn önce'],['CurocX hizmeti',label(info.controller)],['FlowObserver',label(info.observer)]].map(([term,value])=><div key={term}><dt>{term}</dt><dd>{value}</dd></div>)}</dl>}
 <p>Yalnızca CurocXLinuxTunnel izlenir. Durum 10 saniyede bir yenilenir.</p>
 {info&&<><p>{recent?'Yakın zamanda yanıt geldi. Hangi uygulamaların bu tüneli kullandığı ayrıca kontrol edilmeli.':active?'Yakın zamanda yanıt doğrulanamadı. Tünel açık olsa bile trafik geçmeyebilir.':'Bu tüneli kullanıyorsan CurocX Linux VPN Client içinden bağlantıyı kontrol et.'}</p>
 <button onClick={report}>Durum raporunu indir</button><p>Raporda IP adresi, profil adı veya anahtar bulunmaz.</p></>}
 </details>
}
