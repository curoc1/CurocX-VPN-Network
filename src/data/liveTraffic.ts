import { fetchTextBounded } from './cache';
import { coordinate, safeText, unavailable } from './provenance';
import type { AircraftRecord, ShipRecord, TrafficResult } from './traffic';
import { AIRCRAFT_MAX_AGE_SECONDS, AIS_MAX_AGE_SECONDS } from './traffic';
import type { GeographicCenter } from '../lib/trafficView';
export type TrafficKind='aircraft'|'vessels';
export type TrafficRecord=AircraftRecord|ShipRecord;
const sources:Record<string,string>={'ADSB.lol':'https://adsb.lol','OpenSky Network':'https://opensky-network.org','Open Waters':'https://openwaters.io'};
const numeric=(v:unknown,min:number,max:number)=>typeof v==='number'&&Number.isFinite(v)&&v>=min&&v<=max?v:null;
const bearing=(value:unknown)=>typeof value==='number'&&Number.isFinite(value)&&value>=0&&value<360?value:null;
export function parseTrafficEnvelope(value:unknown,kind:TrafficKind,now=new Date()):TrafficResult<TrafficRecord>|null {
  if(!value||typeof value!=='object')return null;
  const row=value as Record<string,unknown>;
  const source=typeof row.source==='string'?row.source:'';
  const allowed=kind==='aircraft'?['ADSB.lol','OpenSky Network']:['Open Waters'];
  const maxAge=kind==='aircraft'?AIRCRAFT_MAX_AGE_SECONDS:AIS_MAX_AGE_SECONDS;
  const validTime=(value:unknown)=>typeof value==='string'&&Number.isFinite(Date.parse(value))&&now.getTime()-Date.parse(value)<=maxAge*1000&&Date.parse(value)-now.getTime()<=15000;
  if(!allowed.includes(source)||!validTime(row.retrievedAt)||!Array.isArray(row.data)||row.data.length>20000||row.count!==row.data.length)return null;
  const retrievedAt=row.retrievedAt as string;
  const provenance={status:'delayed' as const,source,url:sources[source],retrievedAt,note:'Current-view source positions only. Receiver-dependent coverage; not every aircraft/vessel worldwide. Between reports, motion is estimated briefly from course and speed.'};
  const seen=new Set<string>(),data:TrafficRecord[]=[];
  for(const entry of row.data){
    if(!entry||typeof entry!=='object')continue;
    const r=entry as Record<string,unknown>;
    const id=typeof r.id==='string'?r.id.toLowerCase():'';
    const lat=coordinate(r.lat,'lat'),lon=coordinate(r.lon,'lon');
    const altitudeKm=kind==='aircraft'?numeric(r.altitudeKm,-.5,30):0;
    if(!(kind==='aircraft'?/^~?[a-f0-9]{6}$/i:/^[2-7]\d{8}$/).test(id)||seen.has(id)||lat===null||lon===null||altitudeKm===null||!validTime(r.observedAt))continue;
    seen.add(id);
    const base={id,name:safeText(r.name,80)||id,lat,lon,altitudeKm,observedAt:r.observedAt as string,provenance:{...provenance,epoch:r.observedAt as string}};
    if(kind==='aircraft'){
      // The current aircraft feed names its historical ground-track field `heading`.
      const course=bearing(r.course)??bearing(r.track)??(r.course===undefined&&r.track===undefined?bearing(r.heading):null);
      const heading=bearing(r.trueHeading)??bearing(r.true_heading)??(r.course!==undefined||r.track!==undefined?bearing(r.heading):null);
      data.push({...base,heading,course,speedMps:numeric(r.speedMps,0,1500)});
    }else{
      data.push({...base,heading:bearing(r.heading),course:bearing(r.course),speedKnots:numeric(r.speedKnots,0,102.299),
        positionAccuracyM:numeric(r.positionAccuracyM,0,10000)??undefined,type:safeText(r.type,80)??undefined,destination:safeText(r.destination,80)??undefined});
    }
  }
  const attribution:Record<string,string>={};
  if(row.attribution&&typeof row.attribution==='object'&&!Array.isArray(row.attribution)){
    for(const [key,value] of Object.entries(row.attribution).slice(0,16)){const credit=safeText(value,300);if(credit)attribution[safeText(key,80)||'source']=credit;}
  }
  return {data,provenance,providerState:'connected',attribution};
}
export async function loadRegionalTraffic(kind:TrafficKind,center:GeographicCenter,signal:AbortSignal,now?:Date):Promise<TrafficResult<TrafficRecord>> {
  if(signal.aborted)throw new DOMException('Aborted','AbortError');
  const source=kind==='aircraft'?'ADSB.lol / OpenSky Network':'Open Waters';
  try {
    if(coordinate(center.lat,'lat')===null||coordinate(center.lon,'lon')===null)throw new Error('Invalid view');
    const query=new URLSearchParams({lat:String(Math.round(center.lat*100)/100),lon:String(Math.round(center.lon*100)/100),[kind==='aircraft'?'radius':'span']:kind==='aircraft'?'250':'10'});
    const host=typeof location!=='undefined' && location.hostname==='curocx-astra-orbital.curoc1.chatgpt.site' ? 'https://test.curocx.com' : '';
    const raw=await fetchTextBounded(`${host}/api/live/${kind}?${query}`,{signal,maxBytes:8_000_000,timeoutMs:20000});
    const result=parseTrafficEnvelope(JSON.parse(raw),kind,now??new Date());
    if(!result)throw new Error('Invalid observation envelope');
    return result;
  }catch{
    if(signal.aborted)throw new DOMException('Aborted','AbortError');
    return {...unavailable<TrafficRecord[]>(source,kind==='aircraft'?sources['ADSB.lol']:sources['Open Waters'],'Provider unavailable; scene cleared. No synthetic positions.'),providerState:'unavailable'};
  }
}

export function expireTrafficResult(result:TrafficResult<TrafficRecord>,kind:TrafficKind,now=new Date()):TrafficResult<TrafficRecord> {
  if(!result.data)return result;
  const maxAge=(kind==='aircraft'?AIRCRAFT_MAX_AGE_SECONDS:AIS_MAX_AGE_SECONDS)*1000;
  const data=result.data.filter(row=>now.getTime()-Date.parse(row.observedAt)<=maxAge);
  return data.length===result.data.length?result:{...result,data};
}
