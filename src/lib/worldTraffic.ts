import {useEffect,useState} from 'react';
import {VectorTile} from '@mapbox/vector-tile';
import Pbf from 'pbf';
import {parseTrafficEnvelope,type TrafficRecord} from '../data/liveTraffic';
import {EARTH_MEAN_RADIUS_M,positionAccuracy,PRECISE_FIX_GRACE_MS} from './trafficMotion';
const SOURCE='/api/tiles';
type Snapshot={rows:TrafficRecord[];at:number;partial?:boolean;failed?:boolean};
const cache=new Map<typeof aircraft,Snapshot>()
const empty:Snapshot={rows:[],at:0};
const tileZoom=1;
async function aircraft(signal:AbortSignal){
  const res=await fetch('/api/live/world-aircraft',{signal,credentials:'omit'});if(!res.ok)throw Error();
  const body=await res.json(),at=Date.parse(body.retrievedAt);
  if(!Number.isFinite(at)||Date.now()-at>3600000||at>Date.now()+15000)throw Error();
  const result=parseTrafficEnvelope(body,'aircraft',new Date(at));
  if(!result?.data)throw Error();return {rows:result.data,at};
}
async function vesselTile(x:number,y:number,signal:AbortSignal){
  const res=await fetch(`${SOURCE}/${tileZoom}/${x}/${y}`,{signal});if(!res.ok)throw Error();
  const at=Date.parse(res.headers.get('X-Observed-Date')??''),now=Date.now();
  if(!Number.isFinite(at)||now-at>60000||at-now>15000)throw Error();
  const v=new VectorTile(new Pbf(new Uint8Array(await res.arrayBuffer()))).layers.vessels, rows=[];
  if(!v)return {rows:[],at};
  for(let i=0;i<v.length;i++){
    const f=v.feature(i),p=f.properties, point=f.toGeoJSON(x,y,tileZoom).geometry;
    if(point.type!=='Point'||typeof p.age_s!=='number'||!Number.isFinite(p.age_s)||p.age_s<0||p.age_s>300)continue;
    const [lon,lat]=point.coordinates;
    // At zoom one the 4096-unit grid is several kilometres wide. Preserve that distinction from regional AIS fixes.
    const positionAccuracyM=2*Math.PI*EARTH_MEAN_RADIUS_M*Math.cos(lat*Math.PI/180)/(2**tileZoom*v.extent*Math.SQRT2);
    rows.push({id:String(p.mmsi??f.id),name:p.name,lat,lon,altitudeKm:0,heading:p.heading??p.hdg,course:p.cog,
      speedKnots:p.sog,positionAccuracyM,observedAt:new Date(at-1000*p.age_s).toISOString()});
  }
  const result=parseTrafficEnvelope({data:rows,count:rows.length,retrievedAt:new Date(at).toISOString(),source:'Open Waters'},'vessels');
  if(!result?.data)throw Error();
  return {rows:result.data,at};
}
async function vessels(signal:AbortSignal):Promise<Snapshot>{
  // The four zoom-one tiles cover the globe regardless of camera position.
  const tiles=await Promise.allSettled([vesselTile(0,0,signal),vesselTile(1,0,signal),vesselTile(0,1,signal),vesselTile(1,1,signal)]);
  const ok=tiles.flatMap(t=>t.status==='fulfilled'?[t.value]:[])
  if(!ok.length)throw Error()
  return {at:Math.min(...ok.map(t=>t.at)),rows:ok.reduce((rows,t)=>mergeReports(rows,t.rows),[] as TrafficRecord[]),partial:ok.length<4};
}
function useFeed(active:boolean,fetcher:(s:AbortSignal)=>Promise<Snapshot>,period:number,maxAge:number){
  const [snapshot,set]=useState(empty);
  useEffect(()=>{
    if(!active){set(empty);return;}const abort=new AbortController();let timer:ReturnType<typeof setTimeout>;
    const previous=cache.get(fetcher)
    if(previous&&Date.now()-previous.at<maxAge)set(previous)
    async function tick(){try{const value=await fetcher(AbortSignal.any([abort.signal,AbortSignal.timeout(45000)]));if(!abort.signal.aborted){cache.set(fetcher,value);set(value)};}catch{if(!abort.signal.aborted)set(last=>Date.now()-last.at>maxAge?{...empty,failed:true}:{...last,failed:true});}
      if(!abort.signal.aborted)timer=setTimeout(tick,period);}
    void tick();return ()=>{abort.abort();clearTimeout(timer);};
  },[active,fetcher,period,maxAge]);
  return Date.now()-snapshot.at>maxAge&&snapshot.at?{...empty,failed:true}:snapshot;
}
export function useWorldTraffic(airActive:boolean,seaActive:boolean){return {air:useFeed(airActive,aircraft,60000,3600000),sea:useFeed(seaActive,vessels,30000,60000)};}
export function mergeReports(world:TrafficRecord[],local:TrafficRecord[]){
  const rows=new Map(world.map(r=>[r.id,r]));
  for(const r of local){
    const previous=rows.get(r.id);
    if(!previous){rows.set(r.id,r);continue;}
    const delta=Date.parse(r.observedAt)-Date.parse(previous.observedAt);
    const precisionChange=positionAccuracy(previous)-positionAccuracy(r);
    if((Math.abs(delta)<=PRECISE_FIX_GRACE_MS&&precisionChange!==0?precisionChange:delta)>=0)rows.set(r.id,r);
  }
  return [...rows.values()];
}
