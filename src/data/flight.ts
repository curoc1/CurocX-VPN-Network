import {clusterOrientation} from './clusterFlight';
import {Vector3} from 'three';
import { planetById } from './astronomy';
export interface Destination { id:string; name:string; kind:string; position:[number,number,number]; radius:number; }
function body(id:string,position:Destination['position'],radius:number):Destination {
  const p=planetById[id];
  return {id,name:p?.name??'Güneş',kind:p?.kind??'Yıldız',position,radius};
}
// Navigation metadata; ephemeris positions replace the local placeholders before rendering.
export const destinations:Destination[]=[
  body('earth',[0,0,0],2),body('moon',[-3.5,2.4,3.05],.545),body('sun',[63,58,84],10),
  body('mercury',[-78,8,-59],.76),body('venus',[-49,2,-36],1.9),body('mars',[28,-3,-36],1.06),
  body('jupiter',[78,6,-73],8),body('saturn',[122,2,-41],6.4),body('uranus',[169,-1,19],4.2),
  body('neptune',[199,4,-60],4.1),body('pluto',[242,-7,-32],.38),
  {id:'proxima',name:'Proxima Centauri',kind:'Kırmızı cüce yıldız',position:[-320,54,-260],radius:1.5},
  {id:'orion',name:'Orion Bulutsusu',kind:'Yıldız oluşum bölgesi · Hubble görüntüsü',position:[-640,180,410],radius:27},
  {id:'milkyway',name:'Samanyolu',kind:'Galaksimiz · Güneş Sistemi Avcı (Orion) Kolu’nda',position:new Vector3(8/15*175,0,0).applyEuler(clusterOrientation).toArray(),radius:175},
  {id:'nearby',name:'Güneş komşuluğu',kind:'HYG yıldız konumları · 50 parsek',position:[-380,57,-390],radius:94},
  {id:'andromeda',name:'Andromeda',kind:'Sarmal gökada · temsili yapı',position:[1180,330,-920],radius:66}
];
export const byDestination=Object.fromEntries(destinations.map(item=>[item.id,item]));
export const motionKeys:Record<string,[number,number,number]>={
  KeyW:[0,0,-1],ArrowUp:[0,0,-1],KeyS:[0,0,1],ArrowDown:[0,0,1],
  KeyA:[-1,0,0],ArrowLeft:[-1,0,0],KeyD:[1,0,0],ArrowRight:[1,0,0],KeyQ:[0,-1,0],KeyE:[0,1,0]
};
export interface FlightInput { x:number; y:number; z:number; speed:number; boost?:boolean; blocked:boolean; }
export interface FlightTarget { id:string; nonce:number; returning?:boolean; }
