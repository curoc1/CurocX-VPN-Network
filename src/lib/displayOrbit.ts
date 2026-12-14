import { Vector3 } from 'three';
import { byDestination } from '../data/flight';
import {displayAxes,epochSidereal,orbitPosition} from './solarEphemeris';

const spinHours:Record<string,number>={sun:609.1,mercury:1407.6,venus:-5832.5,earth:23.9345,moon:655.72,mars:24.623,jupiter:9.925,saturn:10.7,uranus:-17.24,neptune:16.11,pluto:-153.3};
export function spin(id:string, seconds:number){return (id==="earth"?epochSidereal:0)+2*Math.PI*seconds/((spinHours[id]??Infinity)*3600);}
const earth=new Vector3();
export function scenePosition(id:string,seconds:number,out:Vector3){
 if(id==='earth')return out.set(0,0,0);
 if(id==='moon')return orbitPosition(id,seconds,out);
 if(id==='sun')return orbitPosition('earth',seconds,out).negate();
 if(id in displayAxes)return orbitPosition(id,seconds,out).sub(orbitPosition('earth',seconds,earth));
 return out.set(...(byDestination[id]?.position??[0,0,0] as const));
}
