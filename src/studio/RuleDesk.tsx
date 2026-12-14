import {useState} from 'react'
import {SlidersHorizontal,FileText,Download,Trash2} from 'lucide-react'
const kinds={Limit:'Hız sınırı',Quota:'Kota',Priority:'Öncelik',Block:'Erişim'}
const dirs={In:'İndirme',Out:'Yükleme',Both:'İki yön'}
const levels=['Düşük','Normal','Yüksek','Kritik']
type Kind=keyof typeof kinds
type Rule={id:number,target:string,profile:string,direction:keyof typeof dirs,kind:Kind,value:number,allow:boolean,notify_at:number,path:string}
const empty:Rule={id:0,target:'',profile:'Günlük',direction:'In',kind:'Limit',value:1250,allow:false,notify_at:80,path:''}
let drafts:Rule[]=[]
let previous:Rule[][]=[],next:Rule[][]=[]
function caption(r:Rule){
 return r.kind==='Limit'?r.value/125+' Mbps':r.kind==='Quota'?r.value+' MB · %'+r.notify_at:r.kind==='Priority'?levels[r.value]:r.allow?'İzin ver':'Engelle'
}
function transfer(rows:Rule[]){
 const body={rules:rows.map(r=>({...r,active:false,installed:false})),profiles:[...new Set(rows.map(r=>r.profile))],profile:rows[0].profile,limiter_enabled:false,blocker_enabled:false,priority_enabled:false}
 const anchor=document.createElement('a')
 anchor.href=URL.createObjectURL(new Blob([JSON.stringify(body,null,2)],{type:'application/json'}))
 anchor.download='AgMercegi-taslak.json';anchor.click()
 setTimeout(()=>URL.revokeObjectURL(anchor.href),1000)
}
export default function RuleDesk({initial,apps}:{initial:string,apps:[string,number][]|null}){
 const [rows,set]=useState(drafts),[r,edit]=useState({...empty,target:initial}),[error,fail]=useState('')
 function update(items:Rule[]){
  previous=[...previous.slice(-19),drafts]
  next=[]
  restore(items)
 }
 function restore(items:Rule[]){drafts=items;set(items);fail('');edit({...empty,target:r.target,profile:r.profile})}
 const numeric=r.kind==='Limit'||r.kind==='Quota'
 function valid(row:Rule){
  return row&&Object.hasOwn(kinds,row.kind)&&Object.hasOwn(dirs,row.direction)&&typeof row.target==='string'&&row.target.trim()&&row.target.length<=260&&typeof row.profile==='string'&&row.profile.trim()&&row.profile.length<=80&&Number.isSafeInteger(row.value)&&row.value>=(row.kind==='Limit'||row.kind==='Quota'?1:0)&&(row.kind!=='Priority'||row.value<4)&&typeof row.allow==='boolean'&&Number.isInteger(row.notify_at)&&row.notify_at>=1&&row.notify_at<=100
 }
 async function read(file:File){
  try{
   if(file.size>1000000)throw Error()
   const list=JSON.parse(await file.text()).rules
   if(!Array.isArray(list)||!list.length||list.length>500||!list.every(valid))throw Error()
   const ids=Date.now()
   update([...rows,...list.map(({target,profile,direction,kind,value,allow,notify_at,path},i)=>({id:ids+i,target,profile,direction,kind,value,allow,notify_at,path:typeof path==='string'?path:''}))])
  }catch{fail('Dosya okunamadı. Uygulama adı içeren en fazla 500 Ağ Merceği kuralı seç.')}
 }
 return <div className="workGrid drawer"><section className="workCard"><h2><SlidersHorizontal/>Kural oluştur</h2>
 <p>Taslaklar bu sayfa açıkken saklanır. Ağ ayarları değişmez.</p>
 <label>Uygulama<select value={r.target} onChange={e=>edit({...r,target:e.target.value,path:''})}><option value="">Uygulama seç</option>{[...new Set([...(apps||[]).map(x=>x[0]),r.target])].filter(Boolean).map(n=><option key={n}>{n}</option>)}</select></label>
 <label>Profil<input maxLength={80} value={r.profile} onChange={e=>edit({...r,profile:e.target.value})}/></label>
 <label>Kural türü<select value={r.kind} onChange={e=>edit({...r,kind:e.target.value as Kind,value:({Limit:1250,Block:0,Quota:1000,Priority:1})[e.target.value as Kind]})}>{Object.entries(kinds).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>
 <label>Yön<select value={r.direction} onChange={e=>edit({...r,direction:e.target.value as Rule['direction']})}>{Object.entries(dirs).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>
 {numeric?<label>{r.kind==='Limit'?'Sınır (Mbps)':'Kota (MB)'}<input type="number" step={r.kind==='Limit'?.008:1} value={r.kind==='Limit'?r.value/125:r.value} onChange={e=>edit({...r,value:Math.round(Number(e.target.value)*(r.kind==='Limit'?125:1))})}/></label>:r.kind==='Block'?<label>Karar<select value={Number(r.allow)} onChange={e=>edit({...r,allow:e.target.value==='1'})}><option value="0">Engelle</option><option value="1">İzin ver</option></select></label>:<label>Öncelik<select value={r.value} onChange={e=>edit({...r,value:Number(e.target.value)})}>{levels.map((l,i)=><option value={i} key={l}>{l}</option>)}</select></label>}
 {r.kind==='Quota'&&<label>Uyarı eşiği (%)<input type="number" min="1" max="100" value={r.notify_at} onChange={e=>edit({...r,notify_at:Number(e.target.value)})}/></label>}
 <button className="action" disabled={!valid(r)} onClick={()=>update([...rows.filter(x=>x.id!==r.id),{...r,id:r.id||Date.now()}])}>{r.id?'Taslağı güncelle':'Taslağa ekle'}</button>
 {r.id>0&&<button onClick={()=>edit({...empty,target:r.target})}>Yeni kural</button>}</section>
 <section className="workCard"><h2><FileText/>Taslaklar <span>{rows.length} kural</span></h2>
 <div className="ruleRow">
 <button disabled={!previous.length} onClick={()=>{next.push(drafts);restore(previous.pop()!)}}>Geri al</button>
 <button disabled={!next.length} onClick={()=>{previous.push(drafts);restore(next.pop()!)}}>Yinele</button>
 </div>
 {!rows.length&&<p>Bir uygulama seç veya Ağ Merceği dosyasından kuralları al.</p>}
 {rows.map(x=><div className="ruleRow" key={x.id}><button onClick={()=>edit(x)}>{x.target} · {x.profile} · {dirs[x.direction]}<b>{caption(x)}</b></button><button onClick={()=>update(rows.filter(y=>y.id!==x.id))}><Trash2 size={15}/>Kaldır</button></div>)}
 <label>Ağ Merceği · JSON içe aktar<input type="file" accept=".json" onChange={e=>{const f=e.target.files?.[0];if(f)void read(f);e.target.value=''}}/></label>
 {error&&<p role="alert">{error}</p>}
 <button disabled={!rows.length} onClick={()=>transfer(rows)}><Download size={15}/>Pasif kuralları dışa aktar</button>
 <p>Aktarım yalnızca kuralları kapsar. İçe alınan kurallar kapalı tutulur.</p></section></div>
}
