import {Vector3} from 'three';
import {latLonToVector} from '../data/coordinates';
import {countryLabel,type Location,type Snapshot} from '../data/netflow';

export interface FlowRoute { key:string; end:Location; country:string; count:number; phase:number; rate:number; points:Vector3[] }
const segments=64;
export function arcPoints(origin:Location,end:Location){
 const a=latLonToVector(origin.lat,origin.lon,1), b=latLonToVector(end.lat,end.lon,1);
 const angle=a.angleTo(b), axis=a.clone().cross(b);
 if(axis.lengthSq()<1e-12)axis.crossVectors(a,Math.abs(a.y)<.9?new Vector3(0,1,0):new Vector3(1,0,0));
 axis.normalize();
 return Array.from({length:segments+1},(_,i)=>{
   const t=i/segments, curve=Math.sin(Math.PI*t);
   return a.clone().applyAxisAngle(axis,t*angle)
    .normalize().multiplyScalar(2.006+curve*Math.min(.42,angle*.19));
 });
}
export function flowRoutes(data:Snapshot):FlowRoute[]{
 if(!data.origin)return [];
 const groups=new Map<string,{end:Location;country:string;count:number}>();
 for(const f of data.flows){
   if(!f.point)continue;
   const country=countryLabel(f),key=country+'/'+f.point.lat+'/'+f.point.lon;
   const known=groups.get(key);
   if(known)known.count+=f.count;else groups.set(key,{end:f.point,country,count:f.count});
 }
 return Array.from(groups,([key,g])=>{
   let hash=2166136261;for(const c of key)hash=Math.imul(hash^c.charCodeAt(0),16777619);
   return {...g,key,phase:(hash>>>0)/4294967296,rate:.35+.038*Math.min(7,Math.log2(1+g.count)),points:arcPoints(data.origin!,g.end)};
 });
}

export function distanceCircle(center:Location,km=50){
 const normal=latLonToVector(center.lat,center.lon,1)
 const east=latLonToVector(0,center.lon+90,1)
 const p=normal.clone().applyAxisAngle(east,km/6371).multiplyScalar(2.007)
 return Array.from({length:97},(_,i)=>p.clone().applyAxisAngle(normal,i*Math.PI/48))
}
