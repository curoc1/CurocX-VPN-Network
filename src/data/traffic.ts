import type { DataResult, Provenance } from './provenance';
import { coordinate, safeText, unavailable } from './provenance';

export const OPENSKY_DOCS_URL = 'https://openskynetwork.github.io/opensky-api/rest.html';
export const OPENSKY_TEST_URL = 'https://opensky-network.org/api/states/all?lamin=52&lomin=13&lamax=53&lomax=14';
export interface AircraftRecord {
  id:string;
  name:string;
  lat:number;
  lon:number;
  altitudeKm:number;
  heading:number | null;
  course:number | null;
  speedMps:number | null;
  observedAt:string;
  provenance:Provenance;
}
export interface ShipRecord { id:string; name:string; lat:number; lon:number; altitudeKm:number; observedAt:string; heading:number|null; course:number|null; speedKnots:number|null; positionAccuracyM?:number; type?:string; destination?:string; provenance:Provenance }

export type TrafficProviderState = 'checking' | 'not_connected' | 'connected' | 'unavailable';
export interface TrafficResult<T> extends DataResult<T[]> { providerState: Exclude<TrafficProviderState,'checking'>; attribution?:Record<string,string> }
/** A future authorized proxy supplies public observation data. Credentials never enter this contract. */
export interface TrafficProviderAdapter {
  id:string;
  source:string;
  url:string;
  load:(signal:AbortSignal)=>Promise<unknown>;
}
export const AIRCRAFT_MAX_AGE_SECONDS = 120;
export const AIS_MAX_AGE_SECONDS = 300;
const AIS_DOCS_URL = 'https://www.imo.org/en/OurWork/Safety/Pages/AIS.aspx';

export function trafficProviderState(result: DataResult<unknown> | null): TrafficProviderState {
  if (!result) return 'checking';
  if ('providerState' in result && ['not_connected','connected','unavailable'].includes(String(result.providerState))) return result.providerState as TrafficProviderState;
  return result.provenance.status === 'unavailable' ? 'unavailable' : 'connected';
}

function validSource(source:Pick<TrafficProviderAdapter,'source'|'url'>):boolean {
  try {return !!safeText(source.source,100) && new URL(source.url).protocol === 'https:';} catch {return false;}
}

function recent(time:unknown,now:Date,maxSeconds:number):boolean {
  return typeof time === 'number' && Number.isFinite(time) && Number.isFinite(now.getTime()) && now.getTime()/1000-time <= maxSeconds && time-now.getTime()/1000 <= 15;
}

function validOpenSkyEnvelope(value:unknown,now:Date):value is {time:number;states:unknown[]} {
  if (!value || typeof value !== 'object') return false;
  const row=value as Record<string,unknown>;
  return recent(row.time,now,AIRCRAFT_MAX_AGE_SECONDS) && Array.isArray(row.states) && row.states.length <= 5000;
}

/** Ready for a future authorized source adapter; currently no automatic traffic requests. */
export function parseOpenSkyStates(value: unknown, now = new Date()): AircraftRecord[] {
  if (!value || typeof value !== 'object') return [];
  const payload = value as Record<string, unknown>;
  const current = now.getTime()/1000;
  if (!validOpenSkyEnvelope(payload,now)) return [];
  const output: AircraftRecord[] = [];
  const seen = new Set<string>();
  for (const row of payload.states.slice(0, 500)) {
    if (!Array.isArray(row) || typeof row[0] !== 'string' || !/^[a-f0-9]{6}$/i.test(row[0])) continue;
    const lat = coordinate(row[6], 'lat'), lon = coordinate(row[5], 'lon');
    const time = row[3];
    const altitude = typeof row[13] === 'number' ? row[13] : row[7];
    if (lat === null || lon === null || !recent(time,now,AIRCRAFT_MAX_AGE_SECONDS) || typeof altitude !== 'number' || !Number.isFinite(altitude) || altitude < -500 || altitude > 30_000) continue;
    const id=row[0].toLowerCase();
    if (seen.has(id)) continue;
    seen.add(id);
    const observedAt=new Date(time*1000).toISOString();
    output.push({id,name:safeText(row[1],12)||id,lat,lon,altitudeKm:altitude/1000,observedAt,
      heading:null,course:typeof row[10] === 'number' && Number.isFinite(row[10]) && row[10]>=0 && row[10]<360 ? row[10] : null,
      speedMps:typeof row[9] === 'number' && Number.isFinite(row[9]) && row[9]>=0 && row[9]<1500 ? row[9] : null,
      provenance:{status:'delayed',source:'OpenSky Network',url:OPENSKY_DOCS_URL,retrievedAt:now.toISOString(),epoch:observedAt,note:'Son ADS-B/MLAT raporu; küresel veya kesintisiz kapsama garantisi yok. Ara konum üretilmez.'}});
  }
  return output;
}

export function parseAISSnapshot(value:unknown,source:Pick<TrafficProviderAdapter,'source'|'url'>,now=new Date()):ShipRecord[] {
  if (!validSource(source) || !value || typeof value !== 'object' || !Number.isFinite(now.getTime())) return [];
  const rows=(value as Record<string,unknown>).ships;
  if (!Array.isArray(rows) || rows.length > 5000) return [];
  const output:ShipRecord[]=[]; const seen=new Set<string>();
  for (const value of rows.slice(0,500)) {
    if (!value || typeof value !== 'object') continue;
    const row=value as Record<string,unknown>;
    const id=typeof row.mmsi === 'string' && /^[2-7]\d{8}$/.test(row.mmsi) ? row.mmsi : null;
    const lat=coordinate(row.latitude,'lat'),lon=coordinate(row.longitude,'lon');
    const observed=typeof row.observedAt === 'string' ? Date.parse(row.observedAt) : NaN;
    if (!id || seen.has(id) || lat === null || lon === null || !recent(observed/1000,now,AIS_MAX_AGE_SECONDS)) continue;
    seen.add(id); const observedAt=new Date(observed).toISOString();
    output.push({id,name:safeText(row.name,64)||`MMSI ${id}`,lat,lon,altitudeKm:0,observedAt,
      heading:typeof row.heading === 'number' && Number.isFinite(row.heading) && row.heading>=0 && row.heading<360 ? row.heading : null,
      course:typeof row.course === 'number' && Number.isFinite(row.course) && row.course>=0 && row.course<360 ? row.course : null,
      speedKnots:typeof row.speedKnots === 'number' && Number.isFinite(row.speedKnots) && row.speedKnots>=0 && row.speedKnots<102.3 ? row.speedKnots : null,
      provenance:{status:'delayed',source:source.source,url:source.url,retrievedAt:now.toISOString(),epoch:observedAt,note:'Zaman damgalı AIS raporu; alıcı kapsaması sınırlı olabilir. Ara konum ve rota üretilmez.'}});
  }
  return output;
}

async function readProvider<T>(provider:TrafficProviderAdapter,now:Date,parse:(value:unknown)=>T[]|null):Promise<TrafficResult<T>> {
  if (!validSource(provider) || !safeText(provider.id,80) || !Number.isFinite(now.getTime())) return {...unavailable<T[]>('Sağlayıcı doğrulanamadı',AIS_DOCS_URL,'Geçerli HTTPS kaynak kimliği ve zaman damgası gerekli.'),providerState:'unavailable'};
  const controller=new AbortController();
  let timer:ReturnType<typeof setTimeout>|undefined;
  try {
    const value=await Promise.race([provider.load(controller.signal),new Promise<never>((_,reject)=>{timer=setTimeout(()=>{controller.abort();reject(new Error('Provider timeout'));},7000);})]);
    const data=parse(value);
    if (!data) throw new Error('Invalid provider response');
    return {data,providerState:'connected',provenance:{status:'delayed',source:provider.source,url:provider.url,retrievedAt:now.toISOString(),note:`${data.length} geçerli gözlem. Son rapor konumları; canlı takip veya kesintisiz kapsama garantisi yok.`}};
  } catch {
    return {...unavailable<T[]>(provider.source,provider.url,'Bağlı sağlayıcı şu anda doğrulanabilir gözlem döndürmedi. Zaman aşımı, eski veri veya geçersiz yanıt; sahneye nesne eklenmedi.'),providerState:'unavailable'};
  } finally {if(timer)clearTimeout(timer);}
}

export async function loadAircraft({provider,now=new Date()}:{provider?:TrafficProviderAdapter;now?:Date}={}):Promise<TrafficResult<AircraftRecord>> {
  if (!provider) return {...unavailable<AircraftRecord[]>('ADS-B sağlayıcısı bağlı değil',OPENSKY_DOCS_URL,'PROVIDER NOT CONNECTED · Yetkili ADS-B/MLAT kaynağı bağlanmadı. Otomatik sorgu, örnek uçak veya üretilmiş hareket yok.'),providerState:'not_connected'};
  return readProvider(provider,now,value=>{
    if (!validOpenSkyEnvelope(value,now)) return null;
    const data=parseOpenSkyStates(value,now).map(record=>({...record,provenance:{...record.provenance,source:provider.source,url:provider.url}}));
    return value.states.length && !data.length ? null : data;
  });
}

export async function loadShips({provider,now=new Date()}:{provider?:TrafficProviderAdapter;now?:Date}={}):Promise<TrafficResult<ShipRecord>> {
  if (!provider) return {...unavailable<ShipRecord[]>('AIS sağlayıcısı bağlı değil',AIS_DOCS_URL,'PROVIDER NOT CONNECTED · Yetkili AIS kaynağı bağlanmadı. Örnek gemi, rastgele konum veya üretilmiş hareket yok.'),providerState:'not_connected'};
  return readProvider(provider,now,value=>{
    if (!value || typeof value !== 'object') return null;
    const row=value as Record<string,unknown>;
    if (!Array.isArray(row.ships) || row.ships.length>5000 || typeof row.observedAt!=='string' || !recent(Date.parse(row.observedAt)/1000,now,AIS_MAX_AGE_SECONDS)) return null;
    const data=parseAISSnapshot(value,provider,now);
    return row.ships.length && !data.length ? null : data;
  });
}
