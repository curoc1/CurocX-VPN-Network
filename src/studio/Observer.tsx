import {inventoryCsv} from './inventoryCsv'
import {useEffect,useState} from 'react'
import './Observer.css'

type Proc={pid:number,parent:number|null,name:string}
type Socket={pid:number,protocol:string,state:string,local:{port:number},process:string}
type Inventory={processes:Proc[],services:[string,string][],adapters:{name:string,model:string,mtu:number,speed:number|null,up:boolean}[],rows:Socket[],at:number}
const states:Record<string,string>={running:'Çalışıyor',stopped:'Durdu',missing:'Kayıt yok',paused:'Duraklatıldı'}
const captions=['İşlemler','İşlem ailesi','TCP','UDP','Hizmetler ve sürücüler','Ağ bağdaştırıcıları']
const fields=[['İşlem','PID','Üst işlem','TCP','UDP'],['Üst işlem','PID','Alt işlem','PID'],['Uygulama','PID','Yerel port','Durum'],['Uygulama','PID','Yerel port'],['Windows kaydı','Durum'],['Ad','Model','Durum','Hat hızı','MTU']]
export function Observer(){
 const [tab,choose]=useState(0),[filter,search]=useState(''),[paused,pause]=useState(false)
 const [data,set]=useState<Inventory>(),[error,fail]=useState(false),[revision,refresh]=useState(0)
 useEffect(()=>{
  const controller=new AbortController()
  let timer:number
  async function get(url:string){
   const response=await fetch('/api/'+url,{headers:{'X-Studio':'read'},cache:'no-store',signal:controller.signal})
   if(!response.ok)throw Error()
   return response.json()
  }
  async function read(){
   try{
    const [info,net]=await Promise.all([get('inventory'),get('sockets')])
    if(!controller.signal.aborted){set({...info,rows:net.rows,at:Date.now()});fail(false)}
   }catch{if(!controller.signal.aborted)fail(true)}
   if(!paused&&!controller.signal.aborted)timer=window.setTimeout(read,5000)
  }
  if(!paused||revision>0)read()
  return ()=>{controller.abort();clearTimeout(timer)}
 },[paused,revision])
 const processes=data?.processes||[],sockets=data?.rows||[]
 const names=new Map(processes.map(p=>[p.pid,p.name]))
 const counts=new Map<number,number[]>()
 for(const s of sockets){
  const pair=counts.get(s.pid)||[0,0]
  pair[s.protocol==='TCP'?0:1]++
  counts.set(s.pid,pair)
 }
 const rows:(string|number)[][]=tab===0?processes.map(p=>[p.name,p.pid,p.parent?names.get(p.parent)||p.parent:'—',...(counts.get(p.pid)||[0,0])]).sort((a,b)=>Number(b[3])+Number(b[4])-Number(a[3])-Number(a[4])):
 tab===1?processes.filter(p=>p.parent&&names.has(p.parent)).sort((a,b)=>Number(a.parent)-Number(b.parent)).map(p=>[names.get(p.parent!)!,p.parent!,p.name,p.pid]):
 tab<4?sockets.filter(s=>s.protocol===captions[tab]).map(s=>[s.process,s.pid,s.local.port,...(tab===2?[s.state]:[])]):
 tab===4?(data?.services||[]).map(([name,value])=>[name,states[value]||'Bilinmiyor']):
 (data?.adapters||[]).map(a=>[a.name,a.model||'—',a.up?'Açık':'Kapalı',a.up&&a.speed?a.speed+' Mbps':'—',a.mtu])
 const found=rows.filter(row=>row.join(' ').toLowerCase().includes(filter.trim().toLowerCase()))
 function download(){
  const link=document.createElement('a')
  link.download='CurocX-'+captions[tab]+'.csv'
  link.href=URL.createObjectURL(new Blob([inventoryCsv(fields[tab],found)],{type:'text/csv;charset=utf-8'}))
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),3000)
 }
 return <section className="observer">
 <div className="obsTools"><span role="status">{error?'Okuma başarısız. '+(data?'Son kayıt gösteriliyor.':'Tekrar dene.'):!data?'Okunuyor…':(paused?'Duraklatıldı':'5 saniyede bir yenilenir')+' · '+new Date(data.at).toLocaleTimeString('tr-TR')}</span>
 <button onClick={()=>{refresh(0);pause(!paused)}}>{paused?'İzlemeyi sürdür':'Duraklat'}</button>
 <button onClick={()=>refresh(revision+1)}>Yenile</button></div>
 <div className="obsTabs">{captions.map((c,i)=><button key={c} aria-pressed={tab===i} onClick={()=>{choose(i);search('')}}>{c}</button>)}</div>
 <p>{['Windows işlemlerinin açık TCP ve UDP kayıtları. Sayılar veri miktarını göstermez.','Aynı örnekte bulunan üst ve alt işlemler, işlem kimliğine göre eşleştirilir.','Dinleyen portlar ve TCP bağlantılarının durumu.','UDP uç noktaları bağlantı kurulmadan da açık olabilir.','Yalnızca ilgili hizmet ve sürücü kayıtları sorgulanır. Çalışan hizmet tek başına VPN bağlantısını doğrulamaz.','Hat hızı bağdaştırıcının bildirdiği değerdir. Anlık trafik için genel bakışı aç.'][tab]}</p>
 <div className="obsTools"><input type="search" value={filter} placeholder="Bu listede ara" aria-label="Bu listede ara" onChange={e=>search(e.target.value)}/><span>{found.length} / {rows.length} kayıt</span><button disabled={!found.length} onClick={download}>Görünenleri indir (.csv)</button></div>
 <div className="obsScroll"><table><thead><tr>{fields[tab].map((f,i)=><th key={i}>{f}</th>)}</tr></thead>
 <tbody>{found.map((r,i)=><tr key={i}>{r.map((v,k)=><td key={k}>{v}</td>)}</tr>)}</tbody></table>
 {data&&!found.length&&<p>{filter?'Aramanla eşleşen kayıt yok.':'Bu bölümde kayıt yok.'}</p>}</div>
 </section>
}
