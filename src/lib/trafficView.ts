import { vectorToLatLon } from '../data/coordinates';
export interface GeographicCenter {lat:number;lon:number}
/** OrbitControls targets the globe origin: this is the near-side scene focus, never device location. */
export function cameraGeographicCenter(position:{x:number;y:number;z:number}):GeographicCenter {
  return vectorToLatLon(position);
}
export function materiallyChanged(a:GeographicCenter,b:GeographicCenter,degrees=2):boolean {
  const longitude=Math.abs(((a.lon-b.lon+540)%360)-180)*Math.cos((a.lat+b.lat)*Math.PI/360);
  return Math.hypot(a.lat-b.lat,longitude)>=degrees;
}
