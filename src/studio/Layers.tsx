import {Globe2,Network,Orbit,Plane,Ship,Satellite,Map,Layers} from 'lucide-react'
import {countryLabel,type Flow,type Snapshot,type Location} from '../data/netflow'
import type {TrafficRecord} from '../data/liveTraffic'
export type Target=Pick<Flow,'code'|'count'|'point'>
export function connections(targets:Target[],origin:Location|null):Snapshot{
 return {origin,source:'TCP',at:'',flows:targets.map(t=>({...t,ip:'',city:'',country:'Unknown',protocol:'TCP',processes:[],up:null,down:null}))}
}
export function destinations(data:Snapshot){
 const counts=new globalThis.Map<string,number>()
 for(const f of data.flows){
  const country=countryLabel(f)
  counts.set(country,(counts.get(country)||0)+f.count)
 }
 return [...counts].sort((a,b)=>b[1]-a[1])
}
export function describe(r:TrafficRecord){
 const flight='speedMps' in r
 const speed=flight?r.speedMps===null?null:r.speedMps*3.6:r.speedKnots===null?null:r.speedKnots*1.852
 return [flight?'Uçak':'Gemi',r.name,flight?Math.round(r.altitudeKm*1000).toLocaleString('tr-TR')+' m':'',speed===null?'':Math.round(speed)+' km/sa',r.course===null?'':'Rota '+Math.round(r.course)%360+'°',r.heading===null?'':'Yön '+Math.round(r.heading)%360+'°','Kayıt '+new Date(r.observedAt).toLocaleTimeString('tr-TR')].filter(Boolean).join(' · ')
}
const options=[
 [Satellite,'Uydular','Dünya çevresindeki tahmini konumlar'],
 [Plane,'Uçaklar','Dünya genelindeki uçuşlar'],
 [Ship,'Gemiler','Dünya genelindeki deniz trafiği'],
 [Network,'İnternet','Bu bilgisayarın bağlı olduğu hedefler'],
 [Map,'Ülke sınırları','Ülkeleri incelemek için haritaya dokun'],
 [Orbit,'Yörünge çizgisi','Seçili uydunun bir tam turu'],
 [Globe2,'Ekvator ve dönme ekseni','Dünya’nın yönünü gösterir']
] as const
export function LayerMenu({values,change,show}:{values:boolean[],change:(v:boolean[])=>void,show:()=>void}){
 function preset(all:boolean){
  change(all?options.map(()=>true):[false,false,false,true,true,false,false])
  show()
 }
 return <>
 <div className="presets"><button onClick={()=>preset(true)}><Layers size={16}/>Tümünü birlikte göster</button><button onClick={()=>preset(false)}>Sadece ağım</button></div>
 <div className="choices">{[3,0,1,2,4,5,6].map(i=>{
 const [Icon,title,help]=options[i]
 return <button key={i} aria-pressed={values[i]} onClick={()=>{
 const next=values.map((v,j)=>j===i?!v:v)
 if(i===5&&next[5])next[0]=true
 if(!next[0])next[5]=false
 change(next)
 }}><Icon size={19}/><span>{title}<small>{help}</small></span><b>{values[i]?'Açık':'Kapalı'}</b></button>
 })}</div></>
}

