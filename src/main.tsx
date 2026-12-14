import RuleDesk from './studio/RuleDesk'
import {CountryCard,Highlight,codeOf,idOf,nameOf} from './studio/CountryCard'
import {ThemePicker,DesktopStatus} from './studio/Desktop'
import {Setup,useSetup} from './studio/Setup'
import {useWorldTraffic,mergeReports} from './lib/worldTraffic'
import {StudioSession} from './studio/Identity'
import {Power} from 'lucide-react'
import {countryLabel} from './data/netflow'
import {LayerMenu,connections,destinations,describe,type Target} from './studio/Layers'
import {EarthGrid,SatellitePath} from './scenes/EarthGuides'
import FlowArcs from './scenes/FlowArcs'
import {Rates,TopApps} from './studio/Overview'
import {Layers, X, ChevronDown, Radio, Compass} from 'lucide-react'
import Akis from './studio/Akis'
import Mercek from './studio/Mercek'
import Pulse from './studio/Pulse'
import {useRef} from 'react'
import type {OrbitControls as Controls} from 'three-stdlib'
import {Globe, Plus, Minus, Maximize2,Minimize2,LocateFixed,Map,Upload,RefreshCw} from 'lucide-react'
import {GeographicLines,linePositions} from './scenes/primitives/GeographicLines'
import {getBorderLines,latLonToVector} from './data/geography'
import {getSatellitePosition} from './data/satellites'
import {useState,useEffect,useMemo} from 'react'
import {createRoot} from 'react-dom/client'
import {Canvas} from '@react-three/fiber'
import {OrbitControls,Stars} from '@react-three/drei'
import {Activity,Globe2,SlidersHorizontal,Terminal,Server,Satellite,Ship,Plane,ArrowDown,ArrowUp} from 'lucide-react'
import {MappedBody} from './scenes/MappedBody'
import {orbitNow} from './scenes/FlightSatellites'
import {matchesFamily,satelliteFamilies,type SatelliteFamily} from './data/spacecraft'
import TrafficLayer from './scenes/TrafficLayer'
import FlightSatellites from './scenes/FlightSatellites'
import {getCountry,findCountryAt,vectorToLatLon} from './data/geography'
import {resolveSatelliteTime,loadSatellites,satelliteRefreshDelay,parseTLE,type SatelliteRecord} from './data/satellites'
import {parseTrafficEnvelope} from './data/liveTraffic'

import {Blocks} from 'lucide-react'
import {Toolbox,Diagnostics} from './studio/Toolbox'
import SocketView from './studio/SocketView'
import ApiDesk from './studio/ApiDesk'
import PacketView from './studio/PacketView'
import './style.css'
import './studio/Pages.css'
import {ArrowLeft,Send,Trash2,FileText,CheckCircle2} from 'lucide-react'

type Sample={engine?:'rust'|'python',targets?:Target[],at:number,interfaces:{name:string,rates:number[]}[],apps:[string,number][]|null}
const nav=['Genel bakış','Uygulamalar','API testi','Hız kuralları','VPN ve sunucu','Araçlar']
const icons=[Globe2,Activity,Terminal,SlidersHorizontal,Server,Blocks]
const routes=['','uygulamalar','api','hiz-kurallari','vpn','','','','araclar','soketler','paketler','wifi','gecikme']
const titles=[...nav.slice(0,5),'','','','Araçlar','Soketler','Paketler','Wi-Fi analizi','Gecikme ölçümü']
function routeIndex(){return Math.max(0,routes.indexOf(location.hash.slice(1)))}
function Borders(){
 const lines=useMemo(()=>linePositions(getBorderLines(),2.009),[])
 return <GeographicLines positions={lines} color="#b0e0fa" opacity={.47} width={.8}/>
}
function App({end}:{end:()=>void}){
 const [initial,chooseApp]=useState<string>()
 const [labels,setLabels]=useState(false)
 const [tab,setTab]=useState(routeIndex),[selected,S]=useState<string|null>(null),[iface,I]=useState(''),[samples,H]=useState<Sample[]>([])
 const [layers,L]=useState([true,true,true]),[tle,U]=useState(''),[sat,B]=useState<string|null>('25544')
 const [air,A]=useState<unknown>(),[sea,V]=useState<unknown>(),[notice,N]=useState('')
 const [app,P]=useState('')
 const [endpoint,E]=useState('health'),[output,O]=useState(''),[busy,wait]=useState(false),[response,setResponse]=useState('')
 const page=(tab>=1&&tab<=4)||tab>=8
 function T(i:number){
  const next=routes[i]||''
  if(location.hash.slice(1)!==next)history.pushState(null,'',location.pathname+location.search+(next?'#'+next:''))
  setTab(i)
 }
 useEffect(()=>{
  const back=()=>{setTab(routeIndex());setWide(false);chooseApp(undefined)}
  window.addEventListener('hashchange',back)
  return ()=>window.removeEventListener('hashchange',back)
 },[])
 useEffect(()=>{
  document.title=(titles[tab]||nav[0])+' · CurocX Network Studio'
  if(tab<5||page)window.scrollTo(0,0)
  if(page){setWide(false);document.querySelector('nav .on')?.scrollIntoView({block:'nearest',inline:'nearest'})}
 },[tab,page])
 const setup=useSetup()
 const standalone=document.documentElement.dataset.runtime==='rust'
 const [now,W]=useState(Date.now())
 useEffect(()=>{let done=false;async function poll(){try{const r=await fetch('/api/snapshot',{signal:AbortSignal.timeout(2500)});if(!r.ok)return;const s=await r.json();if(!done)H(h=>(h.at(-1)?.at??0)>=s.at?h:[...h.slice(-899),s])}catch{}}
 fetch('/api/history').then(r=>r.json()).then((rows:Sample[])=>{
 if(!done&&rows.length)H(h=>[...rows.filter(r=>!h.length||r.at<h[0].at),...h].slice(-900))
 }).catch(()=>{})
 poll();const a=setInterval(poll,1000),b=setInterval(()=>W(Date.now()),1000);return()=>{done=true;clearInterval(a);clearInterval(b)}},[])
 const last=samples.at(-1),live=last&&now-last.at<5000
 const name=(last?.interfaces.some(i=>i.name===iface)?iface:'')||last?.interfaces.find(i=>i.name==='Ethernet')?.name||last?.interfaces[0]?.name
 const apps=live?last.apps:null
 const controls=useRef<Controls>(null)
 const [wide,setWide]=useState(false),[borders,setBorders]=useState(true)
 const [network,setNetwork]=useState(true),[path,setPath]=useState(false),[grid,setGrid]=useState(false)
 const [paused,pause]=useState(false)
 type Point={lat:number,lon:number}
 const [manual,setOrigin]=useState<Point|null>(null)
 const [exit,setExit]=useState<(Point&{label:string,source:string})|null>()
 const [focusPoint,setFocusPoint]=useState<Point|null>(null)
 const [retry,checkOrigin]=useState(0)
 const origin=manual||exit||null
 const originLabel=manual?'Harita seçimi':exit?'Genel IP · yaklaşık':exit===null?'IP konumu alınamadı':'IP konumu aranıyor…'
 const autoCentered=useRef(false)
 useEffect(()=>{
  if(!network||manual||paused)return
  const stop=new AbortController()
  async function locate(){
   try{
    const response=await fetch('/api/origin',{signal:stop.signal})
    if(!response.ok)throw Error()
    const result=await response.json()
    if(!Number.isFinite(result.lat)||Math.abs(result.lat)>90||!Number.isFinite(result.lon)||Math.abs(result.lon)>180)throw Error()
    if(!stop.signal.aborted)setExit(result)
   }catch{if(!stop.signal.aborted)setExit(null)}
  }
  locate()
  const timer=setInterval(locate,120000)
  return ()=>{stop.abort();clearInterval(timer)}
 },[network,manual,paused,retry])
 function inspectPoint(point:Point){
  setWide(true)
  aim(point.lat,point.lon,2.25,false)
  if(auto)setRegion(r=>Math.abs(r.lat-point.lat)<1&&Math.abs(r.lon-point.lon)<1?r:{lat:Math.round(point.lat),lon:Math.round(point.lon)})
  setFocusPoint(point)
  N('50 km yarıçap · Ölçek karşılaştırması')
 }
 useEffect(()=>{
  if(!origin||!controls.current||autoCentered.current||page)return
  autoCentered.current=true
  aim(origin.lat,origin.lon,6.45,false)
  setRegion({lat:Math.round(origin.lat),lon:Math.round(origin.lon)})
 },[origin,now,page])
 const [card,setCard]=useState('')
 const focus=card?nameOf(card):null
 function closeCountry(){setCard('');S(null);N('');setFocusPoint(null)}
 function showCountry(label:string,move=false){
  setFocusPoint(null)
  const row=flow.flows.find(f=>countryLabel(f)===label)
  if(!row)return
  if(move&&row.point)aim(row.point.lat,row.point.lon,4.4)
  setCard(row.code);S(idOf(row.code)||null);N('');T(0)
 }
 function pickSurface(lat:number,lon:number){
  setFocusPoint(null)
  const id=findCountryAt(lat,lon)?.id
  const code=id&&codeOf(id)
  S(id||null);N('');setCard(network&&code?code:'')
 }
 const targets=JSON.stringify(live?last.targets||[]:[])
 const flow=useMemo(()=>connections(JSON.parse(targets),origin),[targets,origin])
 const countries=useMemo(()=>destinations(flow),[flow])
 function changeLayers(v:boolean[]){
 L(v.slice(0,3));setNetwork(v[3]);setBorders(v[4]);setPath(v[5]);setGrid(v[6])
 if(!v[0])setCount(null)
 if(v[5]&&!picked)B(records[0]?.id||'25544')
 if(!v[3])closeCountry()
 if(!focusPoint)N('')
 }
 const [region,setRegion]=useState({lat:0,lon:0}),[feed,setFeed]=useState(''),[auto,setAuto]=useState(true)

 const [report,reportAt]=useState('')
 function zoom(factor:number){
 const c=controls.current;if(!c)return
 c.object.position.multiplyScalar(factor);c.update()
 }
 function aim(lat:number,lon:number,d:number,regional=true){
 const c=controls.current;if(!c)return
 c.object.position.copy(latLonToVector(lat,lon,d));c.update();if(regional)follow()
 }
 const world=useWorldTraffic(auto&&!paused&&layers[1],auto&&!paused&&layers[2])
 const settle=useRef(0)
 useEffect(()=>()=>clearTimeout(settle.current),[])
 function follow(){
  clearTimeout(settle.current)
  if(auto)settle.current=window.setTimeout(()=>refresh(false),1000)
 }
 function refresh(force=true){
 const c=controls.current;if(!c)return
 const pos=vectorToLatLon(c.object.position)
 if(!force&&Math.abs(pos.lat-region.lat)<1&&Math.abs(pos.lon-region.lon)<1)return
 setRegion({lat:+pos.lat.toFixed(2),lon:+pos.lon.toFixed(2)});setAuto(true);A(null);V(null);setFocusPoint(null);N('')
 }
 useEffect(()=>{
 const onVis=()=>pause(document.hidden),key=(e:KeyboardEvent)=>{if(e.key==='Escape'&&!document.querySelector('.identity')&&!(e.target instanceof HTMLInputElement||e.target instanceof HTMLSelectElement)){closeCountry();setWide(false);T(0)}}
 document.addEventListener('visibilitychange',onVis);window.addEventListener('keydown',key)
 return()=>{document.removeEventListener('visibilitychange',onVis);window.removeEventListener('keydown',key)}
 },[])
 useEffect(()=>{
 if(!auto||paused||page||(!autoCentered.current&&!region.lat&&!region.lon&&network&&exit===undefined)||(!layers[1]&&!layers[2]))return
 let stopped=false,handle=0
 const cancel=new AbortController()
 async function update(){
 setFeed('Sorgulanıyor')
 const stamp=Date.now()
 const result=await Promise.all(['aircraft','vessels'].map(async (k,i)=>{
 if(!layers[i+1])return ''
 try{
 const r=await fetch('/api/live/'+k+'?lat='+region.lat+'&lon='+region.lon,{signal:cancel.signal})
 if(!r.ok)throw Error()
 const x=await r.json()
 if(!parseTrafficEnvelope(x,i?'vessels':'aircraft'))throw Error()
 if(!stopped)(i?V:A)(x)
 return x.source as string
 }catch{if(!stopped)(i?V:A)(null);return (i?'Gemi':'Uçak')+' verisi yok'}
 }))
 if(stopped)return
 setFeed(result.filter(Boolean).join(' · '));reportAt(new Date(stamp).toLocaleTimeString('tr-TR'))
 handle=window.setTimeout(update,20000)
 }
 update()
 return()=>{stopped=true;cancel.abort();clearTimeout(handle)}
 },[auto,paused,page,region,layers[1],layers[2],network,exit===undefined])
 const [partialCatalog,setPartialCatalog]=useState(false)
 const [catalog,setCatalog]=useState<SatelliteRecord[]>([]),[count,setCount]=useState<number|null>(null)
 const [family,setFamily]=useState<SatelliteFamily>('Tümü')
 const catalogDate=catalog[0]?.provenance.retrievedAt
 useEffect(()=>{
  let stop=false,timer=0
  async function update(){
   try{
    const result=await loadSatellites()
    if(stop)return
    if(result.data?.length){setCatalog(result.data);setPartialCatalog(result.provenance.source.includes('kısmi'))}
    else N('Astra kataloğu yüklenemedi.')
   }catch{if(!stop)N('Uydu verisi alınamadı.')}
   if(!stop)timer=window.setTimeout(update,Math.max(300000,satelliteRefreshDelay()))
  }
  update()
  return ()=>{stop=true;clearTimeout(timer)}
 },[])
 const records=useMemo(()=>(tle?parseTLE(tle,{maxRecords:2000,maxBytes:500000}):catalog).filter(r=>matchesFamily(r,family)),[tle,catalog,family])
 const archive=useMemo(()=>resolveSatelliteTime(records,now,tle?undefined:catalogDate),[records,Math.floor(now/60000),catalogDate,tle])
 const time=useMemo(()=>({seconds:0,origin:performance.now(),archive}),[archive])
 const picked=records.find(x=>x.id===sat)??(path?records[0]:undefined)
 
 const satAt=archive??now
 const satPosition=picked&&tab===6?getSatellitePosition(picked,new Date(satAt)):null
 const satDate=(value:number|string)=>new Date(value).toLocaleString('tr-TR',{dateStyle:'short',timeStyle:'medium'})
 const flights=useMemo(()=>mergeReports(world.air.rows,parseTrafficEnvelope(air,'aircraft',new Date(now))?.data||[]),[world.air.rows,air,now])
 const ships=useMemo(()=>mergeReports(world.sea.rows,parseTrafficEnvelope(sea,'vessels',new Date(now))?.data||[]),[world.sea.rows,sea,now])
 const country=getCountry(selected||'')
 function selectSat(id:string){
 closeCountry()
 B(id)
 const row=records.find(r=>r.id===id)
 if(!row)return
 const pt=getSatellitePosition(row,new Date(orbitNow(time)))
 if(pt){aim(pt.lat,pt.lon,2*(1+pt.altitudeKm/6371)+.65);N(row.name+' · '+Math.round(pt.altitudeKm)+' km')}
 }
 async function load(f:File){
 try{if(f.size>500000)throw Error();const t=await f.text()
 if(!t.trim().startsWith('{')){const list=parseTLE(t,{maxRecords:2000,maxBytes:500000});if(!list.length)throw Error();setFamily("Tümü");U(t);B(list[0].id);N(list.length+' yörünge alındı');return}
 const x=JSON.parse(t)
 if(parseTrafficEnvelope(x,'aircraft')?.data?.length)A(x)
 else if(parseTrafficEnvelope(x,'vessels')?.data?.length)V(x)
 else throw Error();setAuto(false);N('Gözlemler alındı')
 }catch{N('Dosya geçersiz, eski veya 500 KB üzerinde.')}}
 async function test(){
  wait(true);O('');setResponse('')
  const t=performance.now()
  try{
   const r=await fetch('/api/'+endpoint,{signal:AbortSignal.timeout(8000)})
   const body=await r.json()
   setResponse(r.status+' · '+Math.round(performance.now()-t)+' ms')
   O(JSON.stringify(body,null,2))
  }catch{O('Yerel servis yanıt vermedi.')}
  finally{wait(false)}
 }
 function go(i:number){
 chooseApp(undefined)
 T(i)
 if(i===0&&tab===0)setWide(false)
 }
 return <div className={'shell'+(page?' onPage':'')+(wide&&!page?' wide':'')+(labels?' labels':'')}>
 <header className="top">
 <div className="brand"><img src="/curox-word.svg" alt="CUROX"/><span>Studio</span></div>
 <nav>{nav.map((v,i)=>{const Icon=icons[i];const target=i===5?8:i;const active=target===8?tab>=8:tab===i;return <button key={v} aria-current={active?'page':undefined} className={active?'on':''} onClick={()=>go(target)}><Icon size={17}/>{v}</button>})}</nav>
 <div className="health" data-live={!!live}><i/>{live ? (last.engine==='rust'?'Rust · Yerel ölçüm':last.engine==='python'?'Python · Yerel ölçüm':'Yerel ölçüm') : 'Bekleniyor'}<time>{new Date(now).toLocaleTimeString('tr-TR')}</time><ThemePicker/><button className="endStudio" title="Studio’yu kapat" aria-label="Studio’yu kapat" onClick={end}><Power size={15}/><span>Kapat</span></button></div>
 </header>
 <main>
 <div className="overview"><Rates samples={live?samples:[]} iface={name||''} onSelect={I} open={()=>go(5)}/></div>
 <section className="world">
 <div className="orbit-ring"/>
 {network&&<button className="originHint" onClick={()=>T(7)}>Çizgilerin başlangıcı · {originLabel}</button>}
 <div className="sky"><Canvas onCreated={({raycaster})=>{raycaster.params.Points.threshold=.012}} frameloop={paused||page?"never":"always"} camera={{position:[3.78,4.35,-2.10],fov:45}} dpr={[1,1.5]} gl={{antialias:true}} fallback={<p>WebGL kullanılamıyor.</p>}>
 <Stars radius={60} depth={20} count={4400} factor={1.25} fade/><ambientLight intensity={1.6}/><directionalLight position={[4,5,1]} intensity={2}/>
 <group onClick={e=>{if(e.delta>5)return;e.stopPropagation();const pos=vectorToLatLon(e.point);pickSurface(pos.lat,pos.lon)}}><MappedBody id="earth"/></group>
 {!page&&layers[0]&&<FlightSatellites records={records} selectedId={picked?.id??null} time={time} onCount={setCount} accent="#bcdafe" onSelect={selectSat}/>}
 {network&&<FlowArcs data={flow} selected={focus} playing={!paused} focusPoint={focusPoint} accent="#b7e5ef" onPick={c=>showCountry(c)}/>}
 {grid&&<EarthGrid/>}
 {path&&layers[0]&&picked&&<SatellitePath time={time} row={picked}/>}
 <TrafficLayer onSelect={r=>{closeCountry();N(describe(r))}} aircraft={layers[1]?flights:[]} vessels={layers[2]?ships:[]}/>
 {selected&&<Highlight id={selected}/>}
 <OrbitControls ref={controls} onStart={()=>{autoCentered.current=true}} onEnd={follow} enablePan={false} minDistance={2.18} maxDistance={25}/>{borders&&<Borders/>}</Canvas></div>
 <div className="tools">
 <button title="Dünya katmanları" onClick={()=>go(6)}><Layers/></button>
  <button title="Yakınlaştır" onClick={()=>zoom(.8)}><Plus/></button><button title="Uzaklaştır" onClick={()=>zoom(1.25)}><Minus/></button>
 <button title="Başlangıç noktasına git" onClick={()=>{closeCountry();if(origin)inspectPoint(origin);else T(7)}}><LocateFixed/></button>
 <button title="Ülke sınırları" aria-pressed={borders} onClick={()=>setBorders(!borders)}><Map/></button>
 <button title={wide?'Panellere dön':'Dünya görünümünü genişlet'} onClick={()=>{if(wide&&focusPoint){closeCountry();if(origin)aim(origin.lat,origin.lon,6.45,false)}T(0);setWide(!wide)}}>{wide?<Minimize2/>:<Maximize2/>}</button>
 </div>
 {network&&card&&tab===0&&<CountryCard key={card} code={card} locate={point=>{closeCountry();inspectPoint(point)}} close={closeCountry} open={n=>{closeCountry();chooseApp(n);T(1)}}/>}
 <div className="caption">{!card&&country&&<button onClick={()=>S(null)}>{country.name} {country.capital&&' · '+country.capital} <X size={14}/></button>}
 {notice&&<button onClick={()=>{N('');setFocusPoint(null)}}>{notice} <X size={14}/></button>}</div>
 {auto&&(layers[1]||layers[2])&&!card&&!country&&!notice&&<div className="worldStatus">
 {([['Uçak',world.air,layers[1]],['Gemi',world.sea,layers[2]]] as const).map(([label,s,enabled])=>enabled&&<span key={label}>{label} · {!s.at?s.failed?'Bölgesel veri':'Dünya yükleniyor…':(s.partial?'Kısmi':s.failed||now-s.at>300000?'Son kayıt':'Dünya')+' '+new Date(s.at).toLocaleTimeString('tr-TR',{hour:'2-digit',minute:'2-digit'})}</span>)}</div>}
 {layers[0]&&archive&&!card&&<div className="orbitArchive">Uydu arşivi · {satDate(archive)}</div>}
 <div className="bottom">
 <div className="row">{[Satellite,Plane,Ship].map((Icon,i)=><button key={i} aria-pressed={layers[i]} onClick={()=>{if(i===0)setCount(null);changeLayers([...layers.map((v,j)=>i===j?!v:v),network,borders,i===0?false:path,grid])}}><Icon size={17}/>{['Uydu','Uçak','Gemi'][i]} <strong>{[count??records.length,flights.length,ships.length][i].toLocaleString('tr-TR')}</strong></button>)}</div>
 <div className="maplinks"><button className="zone" onClick={()=>go(6)}><Layers size={15}/> Katmanlar</button>
 {network&&<button className="zone netlink" onClick={()=>go(7)}><Globe size={15}/>{countries.length?countries.length+' ülke':'Ağ ayrıntıları'}</button>}</div>
 </div>
 </section>
 <div className="overview"><TopApps apps={apps} open={n=>{chooseApp(n);T(1)}}/></div>
 </main>
 <div className="timeline"><Pulse samples={live?samples:[]} iface={name||''}/></div>
 {tab>=5&&tab<=7&&<><button className="scrim" onClick={()=>go(0)} aria-label="Panele dön"/>
 <aside key={tab} role="dialog" aria-label={titles[tab]||(tab===6?'Dünya katmanları':'Ayrıntılar')}>
 <button className="close" title="Kapat" onClick={()=>go(0)}><X size={18}/></button>
 {tab===5?<Akis samples={live?samples:[]} iface={name||''} onSelect={I}/>:tab===7?<div className="drawer settings"><small>İNTERNET</small><h2>Bağlantılarım nereye gidiyor?</h2>
 <p>Tüm ağ kartlarındaki açık TCP bağlantıları. Her çizgi bir hedefin yaklaşık yerini gösterir. Verinin izlediği yol farklı olabilir.</p>
 <p>Çizgilerin başlangıcı · {originLabel}<br/> {origin&&<>{manual?'Elle seçildi':exit?.label} · {origin.lat.toFixed(2)}°, {origin.lon.toFixed(2)}°<br/></>}Genel IP konumu {exit?.source||'IP verisi'} ile yaklaşık hesaplanır. VPN açıksa çıkış sunucusu görünebilir. 50 km halkası ölçeği gösterir. Gerçek hata daha büyük olabilir.</p>
 {origin&&<button className="action" onClick={()=>{closeCountry();inspectPoint(origin);T(0)}}>Başlangıca git · 50 km</button>}
 <button onClick={()=>{setOrigin(null);setExit(undefined);setFocusPoint(null);checkOrigin(v=>v+1)}}>{manual?'Genel IP’ye dön':'IP konumunu yenile'}</button>
 <button className="action" onClick={()=>{const c=controls.current;setFocusPoint(null);if(c){const pos=vectorToLatLon(c.object.position);setOrigin({lat:+pos.lat.toFixed(2),lon:+pos.lon.toFixed(2)})}T(0)}}>Haritanın ortasından başlat</button>
 <p>IP Geolocation by <a href="https://db-ip.com/" target="_blank" rel="noreferrer">DB-IP</a> · Hedef IP konumları bilgisayarında hesaplanır.</p>
 {!countries.length&&<p>Şu an konumu bilinen bağlantı yok.</p>}
 {countries.map(([name,total])=><button className="proc" key={name} aria-pressed={focus===name} onClick={()=>showCountry(name,true)}>{name}<b>{total} bağlantı</b></button>)}</div>:tab===6?<div className="drawer settings">
 <small>ASTRA</small><h2>Dünya katmanları</h2>
 <LayerMenu values={[...layers,network,borders,path,grid]} change={changeLayers} show={()=>T(0)}/>
 {auto&&(layers[1]||layers[2])&&<p className="coverage">Dünya geneli · {layers[1]&&(world.air.at?world.air.rows.length.toLocaleString('tr-TR')+' uçak · '+new Date(world.air.at).toLocaleTimeString('tr-TR'):world.air.failed?'Uçak akışı alınamadı':'Uçak verisi bekleniyor')} {layers[2]&&(world.sea.at?' · '+world.sea.rows.length.toLocaleString('tr-TR')+' gemi · '+new Date(world.sea.at).toLocaleTimeString('tr-TR')+(world.sea.partial?' (kısmi)':''):world.sea.failed?' · Gemi akışı alınamadı':' · Gemi verisi bekleniyor')}<br/>Dünya’yı çevirince baktığın bölgenin ek kayıtları yüklenir. Yön ve hız varsa son ölçümden itibaren uçaklar için 20, gemiler için 40 saniyeye kadar hareket tahmini yapılır. Eski kayıtlar sabit kalır.</p>}
 <p>Turkuaz çizgiler yaklaşık bağlantı hedeflerini gösterir. Başlangıç {originLabel}.</p>
 {network&&<button className="action" onClick={()=>go(7)}>İnternet ayrıntıları</button>}
 <details><summary>Uydu seçimi ve veri kaynakları</summary>
 <label>Uydu ailesi</label>
  <div className="filter"><select aria-label="Uydu ailesi" value={family} onChange={e=>{setFamily(e.target.value as SatelliteFamily);B(null);setCount(null);N('');L([true,layers[1],layers[2]])}}>{satelliteFamilies.map(v=><option key={v}>{v}</option>)}</select>
 {tle&&<button onClick={()=>{U('');setFamily('Tümü');N('')}}>Kataloğa dön</button>}</div>

 <p>{layers[0]?<>{count??'…'} konum · {family}{picked?' · '+picked.name:''} · {tle?'TLE':catalogDate?'Katalog '+satDate(catalogDate):'Katalog bekleniyor'} · hesaplanan konum{partialCatalog?' · Kısmi güncelleme, tam katalog korundu':''}</>:'Uydu katmanı kapalı'}</p>
 {layers[0]&&<div className="orbitReadout"><strong>{archive?'Sabit arşiv':'SGP4 tahmini'} · {satDate(satAt)}</strong>
 {picked&&<><p>Yörünge verisi · {satDate(picked.epoch)}{Math.abs(satAt-Date.parse(picked.epoch))>259200000?' · Eski veri':''}</p>
 <output>{satPosition?satPosition.lat.toFixed(3)+'° / '+satPosition.lon.toFixed(3)+'° · '+Math.round(satPosition.altitudeKm)+' km':'Bu zamana ait konum hesaplanamadı.'}</output></>}
 <p>Konumlar yörünge verilerinden hesaplanır. Doğrudan uydu ölçümü değildir.</p></div>}
 <button className="action" aria-pressed={labels} onClick={()=>setLabels(!labels)}>Uydu etiketleri · {labels?'Açık':'Kapalı'}</button>
  <section className="sources"><strong>Dünya trafiği</strong>
 <span>{region.lat}° · {region.lon}°</span>
 <button className="region" onClick={()=>refresh()}><RefreshCw size={15}/>Haritanın ortasındaki uçak ve gemileri getir</button>
 <p>{!auto?'Dosyadan gözlem':!layers[1]&&!layers[2]?'Gözlemler kapalı':feed+' · '+report}</p>
 <p>Astra · OpenSky Network · Open Waters. Sayılar dünya ve bölge kayıtlarının birleşimidir.</p>
 <label><Upload size={14}/> Gözlem yükle<input type="file" accept=".json,.tle,.txt" onChange={e=>{const f=e.target.files?.[0];if(f)load(f);e.target.value=''}}/></label></section></details></div>:null}</aside></>}
 {page&&<section key={tab} role="main" className="workPage" aria-label={titles[tab]}>
 <div className="workInner">
 <button className="backHome" title="Kapat" onClick={()=>go(tab>8?8:0)}><ArrowLeft size={16}/> {tab>8?"Araçlara dön":"Genel bakışa dön"}</button>
 {tab!==2&&<h1>{titles[tab]}</h1>}
 {tab===8&&<Toolbox go={go}/>}
 {tab===9&&<SocketView initial={initial}/>}
 {tab===10&&<PacketView/>}
 {(tab===11||tab===12)&&<Diagnostics key={tab} wifi={tab===11}/>}
 {tab===2&&<ApiDesk/>}
 {tab===1&&<Mercek onSockets={v=>{chooseApp(v);T(9)}} initial={initial} apps={apps} onRule={v=>{P(v);T(3)}}/>}
 {tab===2&&<div className="workGrid drawer">
 <section className="workCard"><h2><Terminal/>Yerel istek</h2>
 <p>Bu bilgisayarda çalışan Studio servisinden veri al.</p>
 <label>Uç nokta<select disabled={busy} value={endpoint} onChange={e=>{E(e.target.value);O('');setResponse('')}}>
 <option value="health">GET /api/health</option><option value="snapshot">GET /api/snapshot</option><option value="client">GET /api/client</option></select></label>
 <button className="action" disabled={busy} onClick={test}><Send size={16}/>{busy?'Bekleniyor…':'İstek gönder'}</button>
 <p>{endpoint==='health'?'Servis adı ve çalışma modu':endpoint==='snapshot'?'Anlık ağ hızları, uygulamalar ve hedefler':'VPN hizmetleri ve tünel durumu'}</p></section>
 <section className="workCard"><h2><FileText/>Yanıt <span role="status">{response}</span></h2>
 {output?<pre>{output}</pre>:<p>{busy?'İstek gönderildi.':'İstek gönderdiğinde JSON yanıtını ve yanıt süresini burada göreceksin.'}</p>}</section></div>}
 {tab===3&&<RuleDesk initial={app} apps={apps}/>}
 {tab===4&&<div className="workGrid drawer vpnPage">
 {standalone ? <section className="workCard"><h2><Server/>VPN araçları</h2>
 <p>Bu sürüm Windows hizmetlerini ve tünel durumunu okur. Sunucuda değişiklik yapmaz.</p>
 <p>SSH ile WireGuard veya OpenVPN kurmak için masaüstü sürümünü kullan.</p>
 <a href="https://github.com/curoc1/CurocX-VPN-Network/tree/windows-v1.1.0" target="_blank" rel="noopener noreferrer">Masaüstü sürümünü aç ↗</a></section> :
 <section className="workCard"><h2><Server/>Sunucu kurulumu</h2><Setup state={setup}/></section>}
 <section className="workCard"><h2><Activity/>Bu bilgisayar</h2><DesktopStatus/>
 {!standalone&&<><h3>Kurulum adımları</h3>
 <ol className="setupSteps">{['Motoru seç ve sunucunu tanımla','SSH erişimini kontrol et','Kurulumu onayla ve profili al'].map((step,i)=><li key={step} data-done={!!setup.reply?.profile||!!setup.reply?.ticket&&i<2}><span>{setup.reply?.profile||setup.reply?.ticket&&i<2?<CheckCircle2 size={17}/>:i+1}</span>{step}</li>)}</ol>
 <p>WireGuard ve OpenVPN özel sunucu tüneli kurabilir. Diğer motorlar için taslak oluşturabilirsin.</p></>}</section></div>}
 </div></section>}
 </div>}
createRoot(document.getElementById('root')!).render(<StudioSession>{end=><App end={end}/>}</StudioSession>)
