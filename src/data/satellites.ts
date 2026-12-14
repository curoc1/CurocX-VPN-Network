import { json2satrec, twoline2satrec, propagate, gstime, eciToGeodetic, degreesLat, degreesLong } from 'satellite.js';
import type { SatRec } from 'satellite.js';
import type { DataResult, Provenance } from './provenance';
import { safeText, unavailable } from './provenance';
import { MemoryCache, fetchTextBounded } from './cache';

export type OrbitClass = 'LEO' | 'MEO' | 'GEO' | 'HEO';
export interface SatelliteRecord {
  id: string;
  name: string;
  noradId: number;
  omm?: Parameters<typeof json2satrec>[0];
  line1: string;
  line2: string;
  epoch: string;
  orbitClass: OrbitClass;
  periodMinutes: number;
  inclinationDeg: number;
  eccentricity: number;
  provenance: Provenance;
}
export interface SatellitePosition { lat: number; lon: number; alt: number; altitudeKm: number }

export const CELESTRAK_URL = 'https://celestrak.org/NORAD/elements/';
export const SATELLITE_IDS = [25544, 20580, 24876, 41866] as const;
export const STALE_TLE_DAYS = 3;
export const MAX_PROPAGATION_DAYS = 14;
const DAY_MS = 86_400_000;
const REFRESH_MS = 2 * 60 * 60 * 1_000;
const sessionCache = new MemoryCache<DataResult<SatelliteRecord[]>>();
const propagationCache = new WeakMap<SatelliteRecord, SatRec>();
let nextRefreshAt=0;
let inFlight: Promise<DataResult<SatelliteRecord[]>> | null = null;

export interface SatelliteHealth {
  state: 'fresh' | 'stale' | 'expired' | 'invalid';
  ageDays: number | null;
  canPropagate: boolean;
}

/** Element age is independent from transport (remote/cache) and position kind (always estimated). */
export function getSatelliteHealth(record: Pick<SatelliteRecord, 'epoch'>, now = new Date()): SatelliteHealth {
  const elapsed = Math.abs(now.getTime() - Date.parse(record.epoch));
  if (!Number.isFinite(elapsed)) return {state:'invalid',ageDays:null,canPropagate:false};
  const ageDays = elapsed / DAY_MS;
  return {state:ageDays > MAX_PROPAGATION_DAYS ? 'expired' : ageDays > STALE_TLE_DAYS ? 'stale' : 'fresh',ageDays,canPropagate:ageDays <= MAX_PROPAGATION_DAYS};
}

/** An expired catalog can be inspected at one date supported by its elements. */
export function resolveSatelliteTime(
  records: readonly Pick<SatelliteRecord, 'epoch'>[], now: number, retrievedAt?: string,
): number | undefined {
  const maximumAge = MAX_PROPAGATION_DAYS * DAY_MS;
  const epochs = records.map(record => Date.parse(record.epoch)).filter(Number.isFinite);
  if (!Number.isFinite(now) || epochs.some(epoch => Math.abs(now - epoch) <= maximumAge)) return undefined;
  const archived = epochs.filter(epoch => epoch <= now).sort((left, right) => left - right);
  const retrieved = retrievedAt ? Date.parse(retrievedAt) : NaN;
  if (retrieved <= now && archived.some(epoch => Math.abs(retrieved - epoch) <= maximumAge)) return retrieved;
  return archived[Math.floor(archived.length / 2)];
}

function validChecksum(line: string): boolean {
  if (line.length !== 69 || !/^\d$/.test(line[68])) return false;
  let sum = 0;
  for (const char of line.slice(0, 68)) sum += /\d/.test(char) ? Number(char) : char === '-' ? 1 : 0;
  return sum % 10 === Number(line[68]);
}

function tleEpoch(line: string): string | null {
  const value = line.slice(18, 32);
  if (!/^\d{5}\.\d{8}$/.test(value)) return null;
  const yearPart = Number(value.slice(0, 2));
  const year = yearPart < 57 ? 2000 + yearPart : 1900 + yearPart;
  const day = Number(value.slice(2));
  const yearDays = (Date.UTC(year + 1, 0, 1) - Date.UTC(year, 0, 1)) / DAY_MS;
  if (day < 1 || day >= yearDays + 1) return null;
  return new Date(Date.UTC(year, 0, 1) + Math.round((day - 1) * DAY_MS)).toISOString();
}

/** Broad educational classes, based on mean-motion semimajor axis and eccentricity. */
export function classifyOrbit(meanMotion: number, eccentricity: number): OrbitClass {
  const period = 1440 / meanMotion;
  if (eccentricity > 0.25) return 'HEO';
  if (Math.abs(period - 1436.068) < 30 && eccentricity < 0.05) return 'GEO';
  const n = meanMotion * 2 * Math.PI / 86400;
  const meanAltitude = Math.cbrt(398600.4418 / (n * n)) - 6378.137;
  return meanAltitude < 2000 ? 'LEO' : 'MEO';
}

function elementProvenance(epoch: string, url: string, retrievedAt: string | undefined, now: Date, source = 'CelesTrak · SGP4'): Provenance {
  const age = Math.abs(now.getTime() - Date.parse(epoch)) / DAY_MS;
  const stale = age > STALE_TLE_DAYS;
  const beyond = age > MAX_PROPAGATION_DAYS;
  return {
    status: stale ? 'delayed' : 'estimated', source, url, retrievedAt, epoch,
    note: `SGP4 ile hesaplanan uydu konumu.${stale ? ` Yörünge elemanının epoch farkı ${age.toFixed(1)} gün.` : ''}${beyond ? ` ${MAX_PROPAGATION_DAYS} günlük çizim sınırı aşıldı.` : ''}`,
  };
}

export interface ParseOptions { url?: string; retrievedAt?: string; now?: Date; maxRecords?:number; maxBytes?:number }
export function parseTLE(text: string, {url = CELESTRAK_URL, retrievedAt, now = new Date(), maxRecords=16, maxBytes=64_000}: ParseOptions = {}): SatelliteRecord[] {
  if (!Number.isInteger(maxRecords) || maxRecords<1 || maxRecords>20_000 || !Number.isInteger(maxBytes) || maxBytes<1 || maxBytes>4_000_000 || text.length>maxBytes || new TextEncoder().encode(text).length>maxBytes || !Number.isFinite(now.getTime())) return [];
  const lines = text.replace(/\r/g, '').split('\n').map(line => line.trimEnd()).filter(line => line.length);
  const records: SatelliteRecord[] = [];
  const seen=new Set<number>();
  for (let index = 0; index < lines.length - 1 && records.length < maxRecords; index++) {
    const line1 = lines[index], line2 = lines[index + 1];
    if (!line1.startsWith('1 ') || !line2.startsWith('2 ')) continue;
    if (!validChecksum(line1) || !validChecksum(line2)) continue;
    const cat1 = line1.slice(2, 7).trim(), cat2 = line2.slice(2, 7).trim();
    if (!/^\d{1,5}$/.test(cat1) || cat1 !== cat2) continue;
    const noradId = Number(cat1);
    const epoch = tleEpoch(line1);
    const meanMotion = Number(line2.slice(52, 63));
    const eccentricityText = line2.slice(26, 33);
    const eccentricity = Number(`0.${eccentricityText}`);
    const angles = [line2.slice(8,16), line2.slice(17,25), line2.slice(34,42), line2.slice(43,51)];
    const validAngles = angles.every((value, angleIndex) => /^\s*\d+\.\d+\s*$/.test(value) && Number(value) >= 0 && Number(value) <= (angleIndex === 0 ? 180 : 360));
    if (!epoch || noradId < 1 || !validAngles || !/^\s*\d+\.\d+\s*$/.test(line2.slice(52,63)) || !/^\d{7}$/.test(eccentricityText) || meanMotion <= 0 || meanMotion > 18 || !Number.isFinite(meanMotion)) continue;
    try {
      const satrec = twoline2satrec(line1, line2);
      if (satrec.error || !Number.isFinite(satrec.no)) continue;
      const previous = index > 0 ? lines[index - 1] : '';
      const name = previous && !/^[12] /.test(previous) ? safeText(previous.replace(/^0 /, ''), 80) : null;
      const record: SatelliteRecord = { id: String(noradId), noradId, name: name || `NORAD ${noradId}`, line1, line2, epoch,
        periodMinutes: 1440 / meanMotion, inclinationDeg:Number(line2.slice(8,16)), eccentricity,
        orbitClass: classifyOrbit(meanMotion, eccentricity), provenance: elementProvenance(epoch, url, retrievedAt, now) };
      if (seen.has(noradId)) continue;
      seen.add(noradId);
      propagationCache.set(record, satrec);
      records.push(record);
    } catch { /* A malformed object never reaches the scene. */ }
  }
  return records;
}

export function getSatellitePosition(record: SatelliteRecord, date: Date): SatellitePosition | null {
  const time = date.getTime(), epoch = Date.parse(record.epoch);
  if (!Number.isFinite(time) || !Number.isFinite(epoch) || Math.abs(time - epoch) > MAX_PROPAGATION_DAYS * DAY_MS) return null;
  try {
    let satrec = propagationCache.get(record);
    if (!satrec) { satrec = record.omm ? json2satrec(record.omm) : twoline2satrec(record.line1, record.line2); propagationCache.set(record, satrec); }
    const result = propagate(satrec, date);
    if (!result || !result.position || typeof result.position === 'boolean' || satrec.error) return null;
    const gd = eciToGeodetic(result.position, gstime(date));
    const lat = degreesLat(gd.latitude), lon = degreesLong(gd.longitude), alt = gd.height;
    if (![lat, lon, alt].every(Number.isFinite) || alt < 0 || alt > 100_000) return null;
    return { lat, lon, alt, altitudeKm: alt };
  } catch { return null; }
}

/** One future orbital period, in an Earth-fixed frame; GEO naturally stays near one longitude. */
export function getSatelliteOrbit(record: SatelliteRecord, date: Date, steps = 96): SatellitePosition[] {
  const count = Number.isFinite(steps) ? Math.min(256, Math.max(8, Math.floor(steps))) : 96;
  const positions: SatellitePosition[] = [];
  for (let index = 0; index <= count; index++) {
    const point = getSatellitePosition(record, new Date(date.getTime() + record.periodMinutes * 60_000 * index / count));
    if (!point) break;
    positions.push(point);
  }
  return positions;
}

function refreshProvenance(result: DataResult<SatelliteRecord[]>, now: Date): DataResult<SatelliteRecord[]> {
  if (!result.data) return result;
  const data = result.data.map(record => ({ ...record, provenance: elementProvenance(record.epoch, record.provenance.url, record.provenance.retrievedAt, now, record.provenance.source) }));
  return { data, provenance:{...result.provenance,status:'cached'} };
}

export function clearSatelliteCache(): void { sessionCache.clear(); inFlight = null; nextRefreshAt=0; }

/** Backend retrieval age drives refresh; a failed acquisition still backs off for two hours. */
export function satelliteRefreshDelay(now=Date.now()):number { return Math.max(1000,nextRefreshAt-now+1000); }

export async function loadSatellites({ now = new Date() }: { now?: Date } = {}): Promise<DataResult<SatelliteRecord[]>> {
  const cached = sessionCache.get('satellites', REFRESH_MS-1, now.getTime());
  if (cached) return refreshProvenance(cached, now);
  if (inFlight) return inFlight;
  inFlight = acquireSatellites(now);
  try {
    const result = await inFlight;
    const storedAt = result.provenance.status === 'estimated' && result.provenance.retrievedAt
      ? Math.min(Date.parse(result.provenance.retrievedAt), now.getTime()) : now.getTime();
    nextRefreshAt=storedAt+REFRESH_MS;
    sessionCache.set('satellites', result, storedAt);
    return result;
  } finally { inFlight = null; }
}

export const ACTIVE_GP_URL = 'https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=csv';

type MeanElements = Parameters<typeof json2satrec>[0];
export function parseActiveGP(csv: string, retrievedAt: string, now: Date): SatelliteRecord[] {
  if (csv.length > 8_000_000 || !Number.isFinite(Date.parse(retrievedAt)) || !Number.isFinite(now.getTime())) return [];
  const [header, ...rows] = csv.trim().split(/\r?\n/);
  const fields = header.split(',');
  const numeric = ['NORAD_CAT_ID','MEAN_MOTION','ECCENTRICITY','INCLINATION','RA_OF_ASC_NODE','ARG_OF_PERICENTER','MEAN_ANOMALY','BSTAR','MEAN_MOTION_DOT','MEAN_MOTION_DDOT'];
  if (!['OBJECT_NAME','OBJECT_ID','EPOCH',...numeric].every(k => fields.includes(k))) return [];
  const seen = new Set<number>();
  const records: SatelliteRecord[] = [];
  for (const row of rows) {
    // CelesTrak occasionally quotes an object name containing punctuation.
    const columns = (row.match(/("(?:[^"]|"")*"|[^,]*)(,|$)/g) ?? []).slice(0,fields.length)
      .map(s => s.replace(/,$/,'').replace(/^"(.*)"$/,'$1').replaceAll('""','"'));
    if (columns.length !== fields.length) continue;
    const fieldsByName = Object.fromEntries(fields.map((key,i) => [key,columns[i]]));
    if (numeric.some(key => !fieldsByName[key]?.trim() || !Number.isFinite(Number(fieldsByName[key])))) continue;
    const omm = fieldsByName as unknown as MeanElements;
    const id = Number(omm.NORAD_CAT_ID), motion = Number(omm.MEAN_MOTION), ecc = Number(omm.ECCENTRICITY), inclination = Number(omm.INCLINATION);
    const date = Date.parse(omm.EPOCH.endsWith('Z') ? omm.EPOCH : omm.EPOCH + 'Z');
    if (!Number.isSafeInteger(id) || id < 1 || seen.has(id) || motion <= 0 || motion > 18 || ecc < 0 || ecc >= 1 || inclination < 0 || inclination > 180 || !Number.isFinite(date)) continue;
    if ([omm.RA_OF_ASC_NODE, omm.ARG_OF_PERICENTER, omm.MEAN_ANOMALY].some(value => Number(value) < 0 || Number(value) > 360)) continue;
    const epoch = new Date(date).toISOString();
    seen.add(id);
    records.push({id:String(id), noradId:id, name:safeText(omm.OBJECT_NAME,80) || String(id), omm,
      line1:'', line2:'', epoch, orbitClass:classifyOrbit(motion,ecc), periodMinutes:1440/motion,
      inclinationDeg:inclination, eccentricity:ecc, provenance:elementProvenance(epoch, ACTIVE_GP_URL, retrievedAt, now, 'CelesTrak ACTIVE GP · OMM')});
  }
  return records;
}

async function bundledCatalog(now: Date): Promise<DataResult<SatelliteRecord[]> | null> {
  try {
    const raw = JSON.parse(await fetchTextBounded('/data/active-gp.json', {maxBytes:8_500_000,timeoutMs:20000}));
    if (typeof raw?.csv !== 'string' || typeof raw.retrievedAt !== 'string') return null;
    const data = parseActiveGP(raw.csv, raw.retrievedAt, now);
    if (data.length) return {data, provenance:{status:'cached',source:'CelesTrak ACTIVE · OMM arşivi',url:ACTIVE_GP_URL,retrievedAt:raw.retrievedAt}};
  } catch { /* Keep the same-origin feed available if the packaged catalog fails. */ }
  return null;
}

async function remoteCatalog(now: Date): Promise<DataResult<SatelliteRecord[]> | null> {
  try {
    const value=JSON.parse(await fetchTextBounded('/api/live/satellites',{maxBytes:8_500_000,timeoutMs:15000}));
    if (typeof value?.retrievedAt !== 'string') return null;
    const retrieved = Date.parse(value.retrievedAt);
    if (!Number.isFinite(retrieved) || retrieved > now.getTime()+60_000) return null;
    const data = typeof value.csv === 'string' ? parseActiveGP(value.csv,value.retrievedAt,now)
      : typeof value.tle === 'string' ? parseTLE(value.tle,{now,retrievedAt:value.retrievedAt,maxRecords:20000,maxBytes:4_000_000})
      : [];
    if (!data.length) return null;
    const base=value.baseline
    if(typeof base?.tle==='string' && Date.parse(base.retrievedAt)<=now.getTime()){
      const prior=parseTLE(base.tle,{now,retrievedAt:base.retrievedAt,maxRecords:20000,maxBytes:4_000_000})
      if(prior.length>data.length*1.25 && now.getTime()-medianEpoch(prior)<MAX_PROPAGATION_DAYS*DAY_MS){
        return {data:mergeCatalog(prior,data),provenance:{status:'cached',source:'Astra · kısmi güncelleme',url:CELESTRAK_URL,retrievedAt:base.retrievedAt}}
      }
    }
    const source = safeText(value.source, 120) ?? (typeof value.csv === 'string' ? 'CelesTrak · OMM' : 'CelesTrak · TLE');
    const stale = value.stale_tle === true || /arşiv|bundled|fallback/i.test(source);
    return {data,provenance:{status:stale?'cached':'estimated',source,url:CELESTRAK_URL,retrievedAt:value.retrievedAt,
      note:`${data.length} geçerli yörünge elemanı · SGP4 tahmini`}};
  } catch { /* A provider failure leaves the packaged catalog available. */ }
  return null;
}

function medianEpoch(records: SatelliteRecord[]): number {
  const epochs = records.map(record => Date.parse(record.epoch)).sort((left,right) => left-right);
  return epochs[Math.floor(epochs.length / 2)];
}

export function mergeCatalog(full:SatelliteRecord[],partial:SatelliteRecord[]){
  const map=new Map(full.map(row=>[row.id,row]))
  for(const row of partial){
    const old=map.get(row.id)
    if(!old||Date.parse(row.epoch)>Date.parse(old.epoch))map.set(row.id,row)
  }
  return [...map.values()]
}

async function acquireSatellites(now: Date): Promise<DataResult<SatelliteRecord[]>> {
  const [remote, bundled] = await Promise.all([remoteCatalog(now), bundledCatalog(now)]);
  if(remote?.data && bundled?.data && remote.data.length<bundled.data.length*.8 && now.getTime()-medianEpoch(bundled.data)<MAX_PROPAGATION_DAYS*DAY_MS)
    return {data:mergeCatalog(bundled.data,remote.data),provenance:{...bundled.provenance,source:'Astra · kısmi güncelleme'}}
  if (remote?.data && (!bundled?.data || medianEpoch(remote.data) > medianEpoch(bundled.data))) return remote;
  if (bundled) return bundled;
  const lastKnown = sessionCache.get('satellites', MAX_PROPAGATION_DAYS * DAY_MS, now.getTime());
  if (lastKnown?.data?.length) return refreshProvenance(lastKnown, now);
  return unavailable('CelesTrak', CELESTRAK_URL, 'Güncel kaynak ve tam katalog arşivi açılamadı.');
}
