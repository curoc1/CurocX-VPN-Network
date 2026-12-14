import {useEffect,useMemo,useState} from 'react'
import {Activity,ChevronRight,Wifi,Plug,Network,Code2,ShieldCheck,Download} from 'lucide-react'
import {
 addProbe,latencyCsv,probeAlerts,probeStats,readProbe,readWifiScan,targets,wifiBands,wifiOccupancy,
 type ProbeSample,type ProbeTarget,type ProbeThresholds,type WifiScan,
} from './diagnostics'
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
const timeLabel = new Intl.DateTimeFormat('tr-TR',{hour:'2-digit',minute:'2-digit',second:'2-digit'})
const compactNumber = new Intl.NumberFormat('tr-TR',{maximumFractionDigits:2})
const milliseconds = (value:number|null) => value === null ? '—' : compactNumber.format(value)+' ms'
const errorText = (error:unknown) => error instanceof Error ? error.message : 'Yerel ölçüm servisi yanıt vermedi.'
const defaults:Record<ProbeTarget,ProbeThresholds> = {
 local:{latency:10,jitter:5,loss:10},
 astra:{latency:150,jitter:25,loss:10},
}
const thresholdFields = [
 ['latency','Gecikme (ms)',10_000],['jitter','Dalgalanma (ms)',10_000],['loss','Kayıp (%)',100],
] as const
let sessionHistory:Record<ProbeTarget,ProbeSample[]> = {local:[],astra:[]}

async function requestMeasure(target:ProbeTarget|'wifi', signal:AbortSignal):Promise<unknown>{
 let response:Response
 try{
  response=await fetch('/api/measure/'+target,{headers:{'X-Studio':'read'},signal,cache:'no-store'})
 }catch{
  throw Error('Yerel ölçüm servisi yanıt vermedi.')
 }
 if(response.status===429)throw Error('Birkaç saniye sonra yeniden dene.')
 if(!response.ok)throw Error('Ölçüm alınamadı. Masaüstü bileşenlerini kontrol et.')
 try{return await response.json()}
 catch{throw Error('Yerel ölçüm servisi okunabilir bir yanıt döndürmedi.')}
}

function downloadHistory(target:ProbeTarget, history:ProbeSample[]){
 const blob=new Blob(['\uFEFF',latencyCsv(target,history)],{type:'text/csv;charset=utf-8'})
 const url=URL.createObjectURL(blob)
 const link=document.createElement('a')
 link.href=url
 link.download='curocx-gecikme-'+target+'-'+new Date().toISOString().slice(0,10)+'.csv'
 link.click()
 setTimeout(()=>URL.revokeObjectURL(url),1000)
}

function LatencyChart({samples,threshold}:{samples:ProbeSample[];threshold:number}){
 if(!samples.length)return <p className="diagnosticEmpty">Grafik, ilk ölçüm geldiğinde oluşur.</p>
 const scale=Math.max(1,Math.ceil(threshold*1.1),...samples.map(sample=>sample.ms??0))
 return <figure className="latencyChart" aria-label="Gecikme zaman çizgisi">
  <div className="latencyAxis" aria-hidden="true"><span>{milliseconds(scale)}</span><span>{milliseconds(scale/2)}</span><span>0 ms</span></div>
  <div className="latencyPlot" aria-label={samples.length+' ölçüm; ayrıntılar ölçüm geçmişinde'}>
   <div className="latencyThreshold" style={{bottom:(100*threshold/scale)+'%'}} aria-hidden="true"/>
   <div className="latencyColumns diagBars" aria-hidden="true">{samples.map(({at,ms},i)=><i key={at+'-'+i}
    data-result={ms===null?'lost':ms>=threshold?'high':'reply'}
    title={timeLabel.format(at)+' · '+(ms===null?'Yanıt yok':milliseconds(ms))}
    style={{height:ms===null?'100%':Math.max(2,100*ms/scale)+'%'}}/>)}</div>
  </div>
  <figcaption className="latencyLegend">
   <span><i/>Yanıt</span><span data-result="high"><i/>Eşik ve üzeri</span><span data-result="lost"><i/>Yanıt yok</span><span data-result="limit"><i/>{milliseconds(threshold)} eşiği</span>
  </figcaption>
 </figure>
}

function RoutePulse(){
 const [target,selectTarget]=useState<ProbeTarget>('local')
 const [history,saveHistory]=useState(sessionHistory)
 const [limits,setLimits]=useState<Record<ProbeTarget,Partial<Record<keyof ProbeThresholds,string>>>>({local:{},astra:{}})
 const [range,setRange]=useState(60)
 const [running,setRunning]=useState(false)
 const [error,setError]=useState('')
 useEffect(()=>{
  if(!running)return
  let timer:number|undefined
  const stop=new AbortController()
  async function sample(){
   try{
    const data=await requestMeasure(target,stop.signal)
    if(stop.signal.aborted)return
    const ms=readProbe(data)
    if(ms===undefined)throw Error('Ölçüm servisi geçersiz bir yanıt döndürdü.')
    sessionHistory={...sessionHistory,[target]:addProbe(sessionHistory[target],{at:Date.now(),ms})}
    saveHistory(sessionHistory)
    timer=window.setTimeout(sample,1200)
   }catch(error){
    if(!stop.signal.aborted){setError(errorText(error));setRunning(false)}
   }
  }
  void sample()
  return ()=>{stop.abort();window.clearTimeout(timer)}
 },[running,target])

 const all=history[target]
 const visible=all.slice(-range)
 const stats=probeStats(visible)
 const thresholds={...defaults[target]}
 for(const [key,,max] of thresholdFields){
  const value=Number(limits[target][key])
  if(Number.isFinite(value)&&value>=0.1&&value<=max)thresholds[key]=value
 }
 const alerts=probeAlerts(stats,thresholds)
 const alertText=[
  alerts.latency?'Son gecikme':null,alerts.jitter?'Dalgalanma':null,alerts.loss?'Kayıp':null,
 ].filter(Boolean).join(', ')
 const metrics=[
  ['Son yanıt',stats.latest===null&&stats.count?'Yanıt yok':milliseconds(stats.latest),alerts.latency],
  ['Ortalama',milliseconds(stats.mean),false],
  ['95. yüzdelik',milliseconds(stats.p95),false],
  ['Dalgalanma',milliseconds(stats.jitter),alerts.jitter],
  ['Kayıp',stats.loss===null?'—':'%'+compactNumber.format(stats.loss)+' · '+stats.dropped+'/'+stats.count,alerts.loss],
 ] as const
 function clearHistory(){
  sessionHistory={...sessionHistory,[target]:[]}
  saveHistory(sessionHistory)
 }
 return <section className="workCard diag routePulse">
  <div className="diagTop"><Activity aria-hidden="true"/><strong>RoutePulse</strong>
   <select aria-label="Ölçüm hedefi" value={target} disabled={running} onChange={event=>{
    selectTarget(event.target.value==='astra'?'astra':'local');setError('')
   }}>{Object.entries(targets).map(([id,item])=><option key={id} value={id}>{item.label}</option>)}</select>
   <button type="button" className="action" onClick={()=>{setError('');setRunning(!running)}}>{running?'Durdur':'Ölçümü başlat'}</button>
  </div>
  {error&&<p role="alert" className="diagError">{error}</p>}
  <div className="diagStats">{metrics.map(([label,value,alert])=><span key={label} data-alert={alert}>{label}<strong>{value}</strong></span>)}</div>
  <div className="latencyTools">
   <label>Ekrandaki örnekler <select value={range} onChange={event=>setRange(Number(event.target.value))}>
    {[30,60,120].map(size=><option key={size} value={size}>Son {size}</option>)}
   </select></label>
   <div><button type="button" disabled={!all.length} onClick={()=>downloadHistory(target,all)}><Download size={15} aria-hidden="true"/> Geçmişi CSV indir</button>
    <button type="button" disabled={!all.length||running} onClick={clearHistory}>Geçmişi temizle</button></div>
  </div>
  <LatencyChart samples={visible} threshold={thresholds.latency}/>
  <details className="diagnosticDetails">
   <summary>Uyarı eşikleri</summary>
   <div className="latencyThresholds">{thresholdFields.map(([key,label,max])=><label key={key}>{label}
    <input type="number" min="0.1" max={max} step="any" value={limits[target][key]??String(defaults[target][key])}
     onChange={event=>setLimits({...limits,[target]:{...limits[target],[key]:event.target.value}})}/>
   </label>)}</div>
   <p>Dalgalanma, art arda gelen iki yanıt arasındaki mutlak süre farklarının ortalamasıdır.</p>
  </details>
  {alertText&&<p className="diagAlert" role="status">Eşiğe ulaşan ölçümler · {alertText}</p>}
  <details className="diagnosticDetails">
   <summary>Ölçüm geçmişi · {all.length} örnek</summary>
   {all.length ? <div className="latencyHistory"><table>
    <thead><tr><th scope="col">Saat</th><th scope="col">Gecikme</th><th scope="col">Durum</th></tr></thead>
    <tbody>{[...all].reverse().map(({at,ms},i)=><tr key={at+'-'+i}><td><time dateTime={new Date(at).toISOString()}>{timeLabel.format(at)}</time></td><td>{milliseconds(ms)}</td><td>{ms===null?'Yanıt yok':ms>=thresholds.latency?'Eşiğe ulaştı':'Yanıt alındı'}</td></tr>)}</tbody>
   </table></div> : <p>Bu hedef için henüz ölçüm yok.</p>}
  </details>
  <p>{target==='local'?'Yerel ölçüm, bu bilgisayarın ağ yığınına giden ICMP yanıtını gösterir.':'Astra sunucusu ICMP yanıtlarını kısıtlayabilir.'} Her hedefin son 300 örneği bu sekmede tutulur.</p>
 </section>
}

function AirSight(){
 const [observed,setObserved]=useState<{scan:WifiScan;at:number}>()
 const scan=observed?.scan
 const [error,setError]=useState('')
 const [running,setRunning]=useState(false)
 const [band,setBand]=useState('')
 const [channel,setChannel]=useState<number>()
 const [query,setQuery]=useState('')
 useEffect(()=>{
  if(!running)return
  const stop=new AbortController()
  async function load(){
   try{
    const data=await requestMeasure('wifi',stop.signal)
    if(stop.signal.aborted)return
    const result=readWifiScan(data)
    if(!result)throw Error('Wi-Fi servisi geçersiz bir liste döndürdü.')
    setObserved({scan:result,at:Date.now()})
    setBand(current=>result.rows.some(row=>row.band===current)?current:'')
    setChannel(undefined)
   }catch(error){if(!stop.signal.aborted)setError(errorText(error))}
   finally{if(!stop.signal.aborted)setRunning(false)}
  }
  void load()
  return ()=>stop.abort()
 },[running])
 const visible=useMemo(()=>{
  const text=query.trim().toLocaleLowerCase('tr')
  return (scan?.rows??[]).filter(row=>(!band||row.band===band)&&(!channel||row.channel===channel)&&
   (!text||((row.ssid||'Gizli ağ')+' '+row.security).toLocaleLowerCase('tr').includes(text)))
   .sort((a,b)=>b.rssi_dbm-a.rssi_dbm)
 },[scan,band,channel,query])
 const occupancy=useMemo(()=>wifiOccupancy(scan?.rows??[]),[scan])
 const shownBands=wifiBands.filter(value=>scan?.rows.some(row=>row.band===value))
 return <section className="workCard diag airSight">
  <div className="diagTop"><Wifi aria-hidden="true"/><strong>AirSight</strong><span>Windows’un son Wi-Fi listesi</span>
   <button type="button" className="action" disabled={running} onClick={()=>{setError('');setRunning(true)}}>{running?'Okunuyor…':scan?'Listeyi yeniden oku':'Ağları göster'}</button>
  </div>
  {error&&<p role="alert" className="diagError">{error}</p>}
  {!scan ? <p className="diagnosticEmpty">Kanal görünümü Windows’un son erişim noktası listesine dayanır.</p> : <>
   <p role={scan.unavailable?'status':undefined}>{scan.unavailable
    ? 'Windows Wi-Fi listesine erişemedi. Bağdaştırıcının ve konum erişiminin durumunu kontrol et.'
    : scan.rows.length ? scan.rows.length+' erişim noktası · Liste '+timeLabel.format(observed?.at)+' saatinde okundu.'
    : 'Windows’un son listesinde görünür erişim noktası yok.'}</p>
   {occupancy.length>0&&<div className="wifiOccupancy">
    <div><h3>Kanal yoğunluğu</h3><p>Her düğme, o ana kanalda görülen erişim noktalarını sayar. Ayrıntılar için kanalı seç.</p></div>
    {occupancy.map(group=>{
     const maximum=Math.max(1,...group.channels.map(([,count])=>count))
     return <div key={group.band} className="wifiBand">
      <div><strong>{group.band}</strong>{scan.hints[group.band]?.length>0&&<span>Öneri · {scan.hints[group.band].join(', ')}</span>}</div>
      <div>{group.channels.map(([value,count])=><button type="button" key={value}
       aria-label={group.band+', kanal '+value+', '+count+' erişim noktası'} aria-pressed={band===group.band&&channel===value}
       onClick={()=>{setBand(group.band);setChannel(band===group.band&&channel===value?undefined:value)}}>
       <span>Kanal {value}</span><meter aria-label="Görünen erişim noktası" min={0} max={maximum} value={count}/><b>{count}</b>
      </button>)}</div>
     </div>
    })}
   </div>}
   {!!scan.rows.length&&<>
    <div className="bandRow" aria-label="Erişim noktası filtreleri">
     <label><span>Ağ ara</span><input type="search" value={query} onChange={event=>setQuery(event.target.value)} placeholder="Ağ adı veya güvenlik"/></label>
     <button type="button" aria-pressed={!band} onClick={()=>{setBand('');setChannel(undefined)}}>Tüm bantlar</button>
     {shownBands.map(value=><button type="button" key={value} aria-pressed={band===value&&!channel} onClick={()=>{setBand(value);setChannel(undefined)}}>{value}</button>)}
     {channel&&<button type="button" onClick={()=>setChannel(undefined)}>Kanal {channel} filtresini kaldır</button>}
    </div>
    {visible.length ? visible.map((row,i)=><div className="airRow" key={i}>
     <strong>{row.ssid||'Gizli ağ'} {row.connected&&<small>Bağlı</small>}</strong>
     <span>{row.band} · Kanal {row.channel||'—'} · {row.channel_width_mhz} MHz</span>
     <meter aria-label="Sinyal gücü" min={-100} max={-20} value={Math.max(-100,Math.min(-20,row.rssi_dbm))}/>
     <span>{row.rssi_dbm} dBm</span><span>{row.security}</span>
    </div>) : <p className="diagnosticEmpty">Filtreye uyan erişim noktası yok.</p>}
   </>}
  </>}
 </section>
}

export function Diagnostics({wifi}:{wifi:boolean}){
 return wifi?<AirSight/>:<RoutePulse/>
}
