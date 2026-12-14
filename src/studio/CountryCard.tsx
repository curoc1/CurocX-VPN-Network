import {useEffect,useMemo,useState} from 'react'
import {ArrowLeft,ChevronRight,X} from 'lucide-react'
import iso from '../data/iso.json'
import {getCountryFeatures,countryPolygons} from '../data/geography'
import {GeographicLines,linePositions} from '../scenes/primitives/GeographicLines'
import './CountryCard.css'

const codes:Record<string,string>=iso
export const codeOf=(id:string)=>codes[id]
export const idOf=(code:string)=>Object.keys(codes).find(id=>codes[id]===code)
const names=new Intl.DisplayNames(['tr'],{type:'region'})
export const nameOf=(code:string)=>names.of(code)||code

type Row={point?:[number,number];ip:string;app:string;port:number;count:number}
export function Highlight({id}:{id:string}){
 const lines=useMemo(()=>{
  const shape=getCountryFeatures().find(f=>String(f.id)===id)
  return shape?linePositions(countryPolygons(shape).flat(),2.017):null
 },[id])
 return lines?<GeographicLines positions={lines} width={2} color="#6cf5ed" opacity={.95}/>:null
}

export function CountryCard({code,close,open,locate}:{locate:(point:{lat:number,lon:number})=>void;code:string;close:()=>void;open:(name:string)=>void}){
 const [rows,set]=useState<Row[]|null>(null)
 const [ip,pick]=useState('')
 const [error,fail]=useState(false)
 useEffect(()=>{
  let timer=0
  const stop=new AbortController()
  async function load(){
   try{
    const r=await fetch('/api/country/'+code,{signal:stop.signal})
    if(!r.ok)throw Error()
    const next:Row[]=await r.json()
    if(stop.signal.aborted)return
    set(next);fail(false)
    pick(prev=>next.some(x=>x.ip===prev)?prev:'')
   }catch{if(!stop.signal.aborted)fail(true)}
   if(!stop.signal.aborted)timer=window.setTimeout(load,2500)
  }
  load()
  return ()=>{stop.abort();clearTimeout(timer)}
 },[code])
 const hosts=new Map<string,number>()
 for(const row of rows||[])hosts.set(row.ip,(hosts.get(row.ip)||0)+row.count)
 const target=ip||(hosts.size===1?[...hosts.keys()][0]:'')
 const connections=(rows||[]).filter(r=>!target||r.ip===target)
 const point=target?connections[0]?.point:null
 const total=connections.reduce((n,r)=>n+r.count,0)
 return <section className="countryCard" aria-label="Ülke bağlantıları">
 <header>{ip&&hosts.size>1&&<button aria-label="Hedeflere dön" onClick={()=>pick('')}><ArrowLeft size={17}/></button>}
 <span>{code}</span><strong>{nameOf(code)}</strong>
 <button onClick={close} aria-label="Ülke kutusunu kapat"><X size={17}/></button></header>
 {error?<p>Bağlantılar okunamadı. Yeniden deneniyor.</p>:!rows?<p>Bağlantılar yükleniyor…</p>:!total?<p>Bu ülkede açık TCP bağlantısı yok.</p>:<>
 <p>{target||hosts.size+' farklı hedef'} · {total} TCP bağlantısı</p>
 {point&&<button className="ccLocate" onClick={()=>locate({lat:point[0],lon:point[1]})}>IP tahminine git · {point[0]}°, {point[1]}° · 50 km</button>}
 <div className="ccGrid"><div><span>{target?'Uygulama':'Hedef IP'}</span><span>{target?'Port':'Uygulama'}</span><span>TCP</span></div>
 {target?connections.map(r=><button key={r.app+':'+r.port} onClick={()=>open(r.app)}><span title={r.app}>{r.app}</span><span>{r.port}</span><span>{r.count}</span><ChevronRight size={13}/></button>):
 [...hosts].sort((a,b)=>b[1]-a[1]).map(([addr,n])=><button key={addr} onClick={()=>pick(addr)}><span title={addr}>{addr}</span><span>{new Set(connections.filter(r=>r.ip===addr).map(r=>r.app)).size}</span><span>{n}</span><ChevronRight size={13}/></button>)}</div>
 </>}</section>
}
