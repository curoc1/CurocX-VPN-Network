import {useEffect,useState} from 'react'
import {Palette,Monitor,ChevronDown} from 'lucide-react'
import './Desktop.css'

const themes=[
 ['orbit','Yörünge','#5be6ea','#ac9bff','#112344','#070b15'],
 ['iris','Menekşe','#d1abff','#ff9fc4','#352354','#120e20'],
 ['lagoon','Lagün','#66f3c1','#88caff','#094341','#051515'],
 ['ember','Kehribar','#ffbd76','#ff91af','#492939','#1b1116'],
 ['ice','Buz','#b7deff','#73eeff','#1e384d','#0d1722'],
 ['mono','Grafit','#f9fafb','#b8c2d8','#303844','#101216']
]
export function ThemePicker(){
 const [choice,choose]=useState(()=>themes.find(t=>t[0]===localStorage.getItem('studio-theme'))||themes[0])
 useEffect(()=>{
  const root=document.documentElement
  root.dataset.theme=choice[0]
  ;['--cyan','--violet','--glow','--surface'].forEach((key,i)=>root.style.setProperty(key,choice[i+2]))
  localStorage.setItem('studio-theme',choice[0])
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
 const active=info?.adapter&&info.tunnel==='running'
 const recent=active&&info.handshake!==null&&info.handshake<180
 return <details className="desktopInfo">
 <summary><Monitor size={19}/><span>CurocX VPN Client<strong>{!info?(info===null?'Durum alınamadı':'Kontrol ediliyor…'):recent?'WireGuard · Yakın zamanda yanıt aldı':active?'Tünel açık · Yanıt doğrulanmadı':!info.adapter&&['stopped','missing'].includes(info.tunnel)?'WireGuard tüneli kapalı':'Tünel durumu belirsiz'}</strong></span><ChevronDown size={16}/></summary>
 {info&&<dl>{[['WireGuard hizmeti',label(info.tunnel)],['Tünel adaptörü',info.adapter?'Açık':'Kapalı'],['Son el sıkışma',info.handshake===null?'Bilinmiyor':info.handshake+' sn önce'],['CurocX hizmeti',label(info.controller)],['FlowObserver',label(info.observer)]].map(([term,value])=><div key={term}><dt>{term}</dt><dd>{value}</dd></div>)}</dl>}
 <p>Bu bilgisayarın durumu 10 saniyede bir yenilenir. Sunucu kurulumu mevcut bağlantıyı değiştirmez.</p>
 </details>
}
