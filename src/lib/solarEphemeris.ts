// Astronomy Engine returns geometric J2000 equatorial vectors in AU.
// Preserve north as +Y and right ascension 90 degrees as -Z in the atlas.
import {Body,GeoMoon,GeoMoonState,HelioState,HelioVector,MassProduct,SiderealTime} from 'astronomy-engine';
import {Vector3} from 'three';
export const epoch=Date.now();
export const epochSidereal=SiderealTime(new Date(epoch))*Math.PI/12;
const bodies:Record<string,Body>={mercury:Body.Mercury,venus:Body.Venus,earth:Body.Earth,mars:Body.Mars,jupiter:Body.Jupiter,saturn:Body.Saturn,uranus:Body.Uranus,neptune:Body.Neptune,pluto:Body.Pluto};
const axes:Record<string,number>={moon:.00257,mercury:.3871,venus:.7233,earth:1,mars:1.5237,jupiter:5.2029,saturn:9.537,uranus:19.189,neptune:30.0699,pluto:39.48};
export const displayAxes:Record<string,number>={moon:6,mercury:21,venus:34,earth:49,mars:68,jupiter:99,saturn:137,uranus:176,neptune:211,pluto:242};
export const planetIds=Object.keys(bodies);
const cache=new Map<string,{at:number;pos:Vector3}>();
export function orbitPosition(id:string,seconds:number,out:Vector3,radius=displayAxes[id]){
 const at=Math.floor((epoch+1000*seconds)/1000);
 let sample=cache.get(id);
 if(sample?.at!==at){
   const date=new Date(at*1000),p=id==='moon'?GeoMoon(date):HelioVector(bodies[id],date);
   sample={at,pos:new Vector3(p.x,p.z,-p.y)};cache.set(id,sample);
 }
 return out.copy(sample.pos).multiplyScalar(radius/axes[id]);
}
// The osculating ellipse is tangent to the body's path at the given instant.
export function orbitCurve(id:string,seconds:number,radius=displayAxes[id]){
 const date=new Date(epoch+seconds*1000);
 const s=id==='moon'?GeoMoonState(date):HelioState(bodies[id],date);
 const r=new Vector3(s.x,s.z,-s.y),v=new Vector3(s.vx,s.vz,-s.vy);
 const mu=id==='moon'?MassProduct(Body.Earth)+MassProduct(Body.Moon):MassProduct(Body.Sun)+MassProduct(bodies[id]);
 const h=r.clone().cross(v),ecc=v.clone().cross(h).divideScalar(mu).sub(r.clone().normalize());
 const e=ecc.length(),p=h.lengthSq()/mu,major=ecc.normalize(),minor=h.normalize().cross(major);
 return Array.from({length:193},(_,i)=>{
   const f=i*Math.PI/96;
   return major.clone().multiplyScalar(Math.cos(f)).addScaledVector(minor,Math.sin(f)).multiplyScalar(p/(1+e*Math.cos(f))*radius/axes[id]);
 });
}
