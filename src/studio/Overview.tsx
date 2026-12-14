import {average,curve,type XY} from './series'
import {ArrowDown,ArrowUp,ChevronDown,ChevronRight,Network,Cable,Activity,AppWindow,Globe2,Code2,Gamepad2,Cpu,MessageCircle} from 'lucide-react'
type Sample={at:number,interfaces:{name:string,rates:number[]}[]}
const digits=new Intl.NumberFormat('tr-TR',{minimumFractionDigits:2,maximumFractionDigits:2})
function speed(value:number|undefined){
 if(value==null)return ['—','']
 const b=value*8
 const group=b>=1e9?3:b>=1e6?2:b>=1000?1:0
 return [digits.format(b/1000**group),['bit/sn','Kbps','Mbps','Gbps'][group]]
}
export function Rates({samples,iface,onSelect,open}:{samples:Sample[],iface:string,onSelect:(v:string)=>void,open:()=>void}){
 const last=samples.at(-1), now=last?.at||0
 const rows=samples.slice(-34).filter(s=>now-s.at<=32000).map(s=>({at:s.at,v:s.interfaces.find(i=>i.name===iface)?.rates}))
 return <div className="rates">
  <h2>Ağ trafiği</h2>
  <div className="adaptor"><Cable size={17}/><select aria-label="Ağ kartı" value={iface} onChange={e=>onSelect(e.target.value)}>
  {last?.interfaces.map(i=><option key={i.name}>{i.name}</option>)}</select><ChevronDown size={16}/></div>
  {[ArrowDown,ArrowUp].map((Icon,i)=>{
   const [val,unit]=speed(rows.at(-1)?.v?.[i])
   const values=average(rows.map(r=>({at:r.at,value:r.v?.[i]??null})),5)
   const peak=Math.max(1,...values.map(v=>v??0))*1.12
   const segments:XY[][]=[]
   rows.forEach((r,j)=>{
    if(!r.v)return
    if(!j||!rows[j-1].v||r.at-rows[j-1].at>3500)segments.push([])
    const x=238-(now-r.at)/1000*7.2,y=43-38*values[j]!/peak
    segments.at(-1)?.push({x,y})
   })
   return <div className={'metric m'+i} key={i}>
    <div><Icon size={16}/>{i?'Gönderme':'İndirme'}</div>
    <strong>{val}</strong> <span>{unit}</span>
    <svg viewBox="0 0 240 50" preserveAspectRatio="none" aria-hidden="true">
     <defs><linearGradient id={'wave'+i} x2="0" y2="100%"><stop stopColor="currentColor" stopOpacity=".33"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/></linearGradient></defs>
     {segments.map((a,j)=>{
      const d=curve(a)
      return <g key={j}><path fill={'url(#wave'+i+')'} d={d+' L '+a.at(-1)!.x+' 50 L '+a[0].x+' 50 Z'}/><path fill="none" stroke="currentColor" strokeWidth="1.7" d={d}/></g>
     })}
    </svg>
   </div>
  })}
  <button className="link" onClick={open}><Activity size={16}/>Trafik ayrıntıları <ChevronRight size={15}/></button>
 </div>
}
function appIcon(name:string){
 if(/chrome|firefox|msedge|browser/i.test(name))return Globe2
 if(/game|steam|roblox/i.test(name))return Gamepad2
 if(/discord|telegram|whatsapp/i.test(name))return MessageCircle
 if(/node|code|python/i.test(name))return Code2
 if(/system|svchost/i.test(name))return Cpu
 return AppWindow
}
export function TopApps({apps,open}:{apps:[string,number][]|null,open:(name?:string)=>void}){
 const total=apps?.reduce((a,r)=>a+r[1],0)??0
 return <div className="leaders">
 <h2>Bağlantılar</h2>
 <div className="summary"><Network size={16}/>{apps?total:'—'} TCP <span/> {apps?.length??'—'} uygulama</div>
 <div className="ranking">
 {apps?.slice(0,5).map(([name,n])=>{
 const Icon=appIcon(name)
 return <button key={name} onClick={()=>open(name)} title={name}>
  <i><Icon size={18}/></i>
  <span className="appname">{name.replace(/\.exe$/i,'')}</span><b>{n}</b>
  <div><span style={{width:100*n/total+'%'}}/></div>
 </button>})}
 {!apps?.length&&<p>{apps?'Açık bağlantı yok':'Ölçüm bekleniyor'}</p>}
 </div>
 <button className="link" onClick={()=>open()}>Tüm uygulamalar <ChevronRight size={16}/></button>
 </div>
}
