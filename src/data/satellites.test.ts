import { afterEach, describe, expect, it, vi } from 'vitest';
import { Vector3 } from 'three';
import {
  mergeCatalog,clearSatelliteCache, getSatelliteOrbit, getSatellitePosition, loadSatellites,
  MAX_PROPAGATION_DAYS, parseActiveGP, parseTLE, resolveSatelliteTime,
} from './satellites';
import {
  propagateWindow, recordAtPoint, satellitePositionVector, satelliteWindowFraction,
} from './satelliteBatch';
import { cappedSatelliteLength, projectedPixels } from '../lib/satelliteRange';

// Vallado et al., Revisiting Spacetrack Report #3, Rev. 3, Appendices D and E.
// https://celestrak.org/publications/AIAA/2006-6753/AIAA-2006-6753-Rev3.pdf
const vanguardTLE = [
  'VANGUARD 1',
  '1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753',
  '2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667',
].join('\n');
const epoch = Date.parse('2000-06-27T18:50:19.734Z');
const day = 86_400_000;
const vanguard = parseTLE(vanguardTLE, {now:new Date(epoch)})[0];
const ommHeader = 'OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,NORAD_CAT_ID,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT';
function ommCSV(at: number) {
  return `${ommHeader}\n"Vanguard, 1",1958-002B,${new Date(at).toISOString()},10.82419157,0.1859667,34.2682,348.7242,331.7664,19.3264,100005,2.8098e-5,0.00000023,0`;
}

/** Project the published TEME coordinates independently of satellite.js. */
function referenceGeodetic(at: number, [x, y, z]: [number, number, number]) {
  const jd = at / day + 2440587.5;
  const centuries = (jd - 2451545) / 36525;
  const gmst = 280.46061837 + 360.98564736629 * (jd - 2451545)
    + 0.000387933 * centuries ** 2 - centuries ** 3 / 38_710_000;
  const longitude = Math.atan2(y, x) * 180 / Math.PI - gmst;
  const lon = ((longitude + 180) % 360 + 360) % 360 - 180;
  const p = Math.hypot(x, y), semiMajorAxis = 6378.137, eccentricitySquared = 0.00669437999014;
  let lat = Math.atan2(z, p * (1 - eccentricitySquared)), radius = semiMajorAxis;
  for (let i=0;i<8;i++) {
    radius = semiMajorAxis / Math.sqrt(1 - eccentricitySquared * Math.sin(lat) ** 2);
    lat = Math.atan2(z + eccentricitySquared * radius * Math.sin(lat), p);
  }
  return {lat:lat * 180 / Math.PI,lon,alt:p / Math.cos(lat) - radius};
}

afterEach(() => {
  clearSatelliteCache();
  vi.unstubAllGlobals();
});

describe('Satellite UTC clock and Earth-fixed positions', () => {
  it('matches published SGP4 positions at epoch and six hours later', () => {
    expect(Date.parse(vanguard.epoch)).toBe(epoch);
    const cases: {minutes:number; teme:[number,number,number]}[] = [
      {minutes:0,teme:[7022.46529266,-1400.08296755,0.03995155]},
      {minutes:360,teme:[-7154.03120202,-3783.17682504,-3536.19412294]},
    ];
    for (const {minutes,teme} of cases) {
      const at = epoch + minutes * 60_000;
      const point = getSatellitePosition(vanguard, new Date(at))!;
      const expected = referenceGeodetic(at, teme);
      expect(point.lat).toBeCloseTo(expected.lat, 4);
      expect(point.lon).toBeCloseTo(expected.lon, 4);
      expect(point.altitudeKm).toBeCloseTo(expected.alt, 1);
    }
  });

  it('advances northeast at the reference epoch and agrees with the rendered path', () => {
    const start = getSatellitePosition(vanguard,new Date(epoch))!;
    const following = getSatellitePosition(vanguard,new Date(epoch+30_000))!;
    expect(following.lat).toBeGreaterThan(start.lat);
    expect((following.lon-start.lon+540)%360-180).toBeGreaterThan(0);
    const path = getSatelliteOrbit(vanguard,new Date(epoch),120);
    expect(path).toHaveLength(121);
    expect(path[0]).toEqual(start);
    expect(path[1]).toEqual(getSatellitePosition(vanguard,new Date(epoch+vanguard.periodMinutes*500)));
    const east = satellitePositionVector({lat:0,lon:90,alt:0,altitudeKm:0});
    expect(east.z).toBeCloseTo(-2, 8);
  });

  it('interpolates toward the correct future endpoint and keeps catalog indices when a sibling expires', () => {
    const expiresDuringWindow = {...vanguard,id:'expired-next',epoch:new Date(epoch-MAX_PROPAGATION_DAYS*day+1).toISOString()};
    const records = [expiresDuringWindow,vanguard];
    const frame = propagateWindow(records,epoch,6500);
    expect([...frame.indices]).toEqual([0,1]);
    expect(recordAtPoint(records,frame,1)).toBe(vanguard);
    expect([...frame.nextPositions.slice(0,3)]).toEqual([...frame.positions.slice(0,3)]);
    const interpolated = new Vector3().fromArray(frame.positions,3)
      .lerp(new Vector3().fromArray(frame.nextPositions,3),satelliteWindowFraction(frame,epoch+3250));
    const exact = satellitePositionVector(getSatellitePosition(vanguard,new Date(epoch+3250))!);
    expect(interpolated.distanceTo(exact)).toBeLessThan(0.00005);
    expect(satelliteWindowFraction(frame,epoch-1)).toBe(0);
    expect(satelliteWindowFraction(frame,epoch+7000)).toBe(1);
  });

  it('keeps drawable elements on the current clock and freezes an expired catalog at a supported UTC date', () => {
    const fetched = new Date(epoch+day).toISOString();
    expect(resolveSatelliteTime([vanguard],epoch+MAX_PROPAGATION_DAYS*day,fetched)).toBeUndefined();
    expect(resolveSatelliteTime([vanguard],epoch+(MAX_PROPAGATION_DAYS+20)*day,fetched)).toBe(epoch+day);
    expect(resolveSatelliteTime([vanguard],epoch+40*day,new Date(epoch+39*day).toISOString())).toBe(epoch);
    const frame = propagateWindow([vanguard],epoch,0);
    expect(frame.nextPositions).toEqual(frame.positions);
    expect(satelliteWindowFraction(frame,epoch+10_000)).toBe(0);
    expect(getSatellitePosition(vanguard,new Date(epoch+(MAX_PROPAGATION_DAYS+1)*day))).toBeNull();
  });
});

describe('Satellite catalog provenance', () => {
  it('retains a six-digit NORAD ID and distinguishes its epoch from the retrieval date', () => {
    const retrievedAt = new Date(epoch+5*day).toISOString();
    const [record] = parseActiveGP(ommCSV(epoch),retrievedAt,new Date(epoch+5*day));
    expect(record.name).toBe('Vanguard, 1');
    expect(record.noradId).toBe(100005);
    expect(record.epoch).toBe(new Date(epoch).toISOString());
    expect(record.provenance.retrievedAt).toBe(retrievedAt);
    expect(record.provenance.status).toBe('delayed');
  });

  it('chooses by element epoch and falls back without requesting a provider from the browser', async () => {
    const now = new Date(epoch+6*day);
    const bundled = {csv:ommCSV(epoch-day),retrievedAt:now.toISOString()};
    const response = vi.fn(async (url: string) => url === '/api/live/satellites'
      ? Response.json({tle:vanguardTLE,count:1,retrievedAt:new Date(epoch+day).toISOString(),source:'CelesTrak ACTIVE GP/TLE'})
      : Response.json(bundled));
    vi.stubGlobal('fetch',response);
    const newer = await loadSatellites({now});
    expect(newer.data?.[0].noradId).toBe(5);
    expect(newer.provenance.status).toBe('estimated');

    clearSatelliteCache();
    response.mockImplementation(async (url: string) => url === '/api/live/satellites'
      ? new Response(null,{status:503})
      : Response.json(bundled));
    const fallback = await loadSatellites({now});
    expect(fallback.data?.[0].noradId).toBe(100005);
    expect(fallback.provenance.status).toBe('cached');
    expect(response.mock.calls.map(([url]) => url)).toEqual(['/api/live/satellites','/data/active-gp.json','/api/live/satellites','/data/active-gp.json']);
  });
});

it('caps close spacecraft by projected CSS pixels', () => {
  const angle = 2.4, height = 900, length = 0.022;
  const limited = cappedSatelliteLength(length,0.15,height,angle,18);
  expect(projectedPixels(limited,0.15,height,angle)).toBeCloseTo(18);
  expect(cappedSatelliteLength(length,12,height,angle,18)).toBe(length);
});

it('retains missing spacecraft and never downgrades an epoch on partial refresh',()=>{
 const other={...vanguard,id:'6'}
 const next={...vanguard,epoch:new Date(epoch+day).toISOString()}
 expect(mergeCatalog([vanguard,other],[next])).toEqual([next,other])
 expect(mergeCatalog([next,other],[vanguard])).toEqual([next,other])
})
