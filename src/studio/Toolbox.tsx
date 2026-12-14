import {useEffect,useState} from 'react'
import {Activity,ChevronRight,Wifi,Plug,Network,Code2,ShieldCheck} from 'lucide-react'
import './Toolbox.css'
const tools=[
 [9,Plug,'Canlı soketler','Uygulama, port ve bağlantı durumunu izle.','SocketView'],
 [10,Network,'Paket inceleme','PCAP veya PCAPNG dosyanı yerel olarak incele.','PacketScope'],
 [11,Wifi,'Wi-Fi analizi','Sinyal gücünü ve kanal yoğunluğunu karşılaştır.','AirSight'],
 [12,Activity,'Gecikme ölçümü','Yanıt sürelerini, dalgalanmayı ve kaybı izle.','RoutePulse'],
 [2,Code2,'API Stüdyosu','HTTP ve GraphQL isteklerini koleksiyonlara ayır.','API Studio'],
 [4,ShieldCheck,'VPN ve sunucu','Profil oluştur, tünel ve servis durumunu kontrol et.','CurocX VPN']
] as const
export function Toolbox({go}:{go:(i:number)=>void}){
 return <><div className="toolGrid">{tools.map(([i,Icon,title,desc,brand])=><button key={i} onClick={()=>go(i)}>
 <span><Icon size={22}/>{brand}<ChevronRight size={18}/></span><strong>{title}</strong><small>{desc}</small></button>)}</div>
 <div className="nativeNote">Masaüstü sürümünde ayrıca CurocX Shell, TunnelGuard, NetPulse ve RateShield modüllerine sol menüden ulaşabilirsin.</div></>
}
type Scan={backend:string,unavailable:boolean,hints:Record<string,number[]>,rows:{ssid:string,band:string,channel:number,channel_width_mhz:number,rssi_dbm:number,security:string,connected:boolean}[]}
export function Diagnostics({wifi}:{wifi:boolean}){
 const [target,setTarget]=useState('local'),[scan,setScan]=useState<Scan>(),[error,fail]=useState(''),[run,start]=useState(false),[values,save]=useState<(number|null)[]>([]),[band,select]=useState('')
 useEffect(()=>{
  if(!run)return
  let timer=0
  const stop=new AbortController()
  async function sample(){
   try{
    const res=await fetch('/api/measure/'+(wifi?'wifi':target),{headers:{'X-Studio':'read'},signal:stop.signal})
    if(!res.ok)throw Error(res.status===429?'Birkaç saniye sonra yeniden dene.':'Ölçüm alınamadı. Masaüstü bileşenlerini kontrol et.')
    const data=await res.json()
    if(stop.signal.aborted)return
    if(wifi){setScan(data);start(false)}
    else{save(old=>[...old.slice(-59),data.ms]);timer=window.setTimeout(sample,1200)}
   }catch(e){if(!stop.signal.aborted){fail((e as Error).message);start(false)}}
  }
  sample()
  return ()=>{stop.abort();clearTimeout(timer)}
 },[run,target,wifi])
 const valid=values.filter((v):v is number=>v!==null)
 const avg=(a:number[])=>a.length?(a.reduce((s,n)=>s+n,0)/a.length).toLocaleString('tr-TR',{maximumFractionDigits:2})+' ms':'—'
 const diffs=values.flatMap((v,i)=>v!==null&&i&&values[i-1]!==null?[Math.abs(v-values[i-1]!)]:[])
 return <div className="workCard diag"><div className="diagTop">
 {wifi?<><Wifi/><strong>AirSight</strong><span>Windows’un son Wi-Fi ölçümleri</span></>:<><Activity/><strong>RoutePulse</strong>
 <select aria-label="Ölçüm hedefi" value={target} disabled={run} onChange={e=>{setTarget(e.target.value);save([])}}><option value="local">Bu bilgisayar · 127.0.0.1</option><option value="astra">Astra · test.curocx.com</option></select></>}
 <button className="action" disabled={wifi&&run} onClick={()=>{fail('');start(!run)}}>{wifi?(run?'Okunuyor…':'Ağları göster'):run?'Durdur':'Ölçümü başlat'}</button></div>
 {error&&<p role="alert">{error}</p>}
 {wifi?scan?<><div className="bandRow">{['',...Object.keys(scan.hints)].map(b=><button key={b} aria-pressed={band===b} onClick={()=>select(b)}>{b?b+' · Önerilen kanal '+scan.hints[b][0]:'Tüm bantlar'}</button>)}</div>
 {!scan.rows.length&&<p>{scan.unavailable?'Windows ağ listesine erişemedi. Wi-Fi ve konum iznini kontrol et.':'Görünür ağ yok. Wi-Fi adaptörünü kontrol et.'}</p>}
 {scan.rows.filter(r=>!band||r.band===band).map((r,i)=><div className="airRow" key={i}><strong>{r.ssid||'Gizli ağ'} {r.connected?'· Bağlı':''}</strong><span>{r.band} · Kanal {r.channel||'—'} · {r.channel_width_mhz} MHz</span><meter min={-100} max={-20} value={r.rssi_dbm}/><span>{r.rssi_dbm} dBm</span><span>{r.security}</span></div>)}</>:<p>Wi-Fi listesini okumak bağlantını değiştirmez. Kanal önerileri görünen ağlara göre hesaplanır.</p>:
 <><div className="diagStats">{[['Ortalama',avg(valid)],['Dalgalanma',avg(diffs)],['Kayıp',values.length?((1-valid.length/values.length)*100).toFixed(1)+'%':'—'],['Örnek',values.length]].map(([k,v])=><span key={k}>{k}<strong>{v}</strong></span>)}</div>
 <div className="diagBars">{values.map((v,i)=><i key={i} title={v===null?'Yanıt yok':v+' ms'} style={{height:v===null?'100%':Math.max(3,95*v/Math.max(1,...valid))+'%',background:v===null?'#fd928e':'var(--cyan)'}}/>)}</div>
 <p>Son 60 ICMP ölçümü · Kırmızı sütunlar yanıt alınmayan denemeleri gösterir. {target==='local'?'Yerel test internet gecikmesini ölçmez.':'Sunucu ICMP yanıtlarını kısıtlayabilir.'}</p></>}
 </div>
}
