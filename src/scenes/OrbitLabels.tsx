import {useMemo,useRef} from 'react';
import {Html} from '@react-three/drei';
import {useFrame} from '@react-three/fiber';
import {Group,Vector3} from 'three';
import type {SatelliteRecord} from '../data/satellites';
import {orbitDestinations} from '../data/orbitDestinations';
import type {OrbitFrame} from './FlightSatellites';

export default function OrbitLabels({frame,records,selectedId,fraction,onSelect}:{selectedId:string|null;frame:OrbitFrame;records:SatelliteRecord[];fraction:()=>number;onSelect:(id:string)=>void}){
 const root=useRef<Group>(null);
 const buttons=useRef(new Map<string,HTMLButtonElement>());
 const wanted=useMemo(()=>{
   const slots=new Map(orbitDestinations.map(target=>[String(target.id),-1]));
   frame.indices.forEach((index,slot)=>{const id=records[index]?.id;if(slots.has(id))slots.set(id,slot);});
   return orbitDestinations.flatMap(target=>{const slot=slots.get(target.id)??-1;return slot<0?[]:[{...target,slot}];});
 },[frame.indices,records]);
 const vectors=useMemo(()=>({world:new Vector3(),ray:new Vector3(),closest:new Vector3()}),[]);
 useFrame(({camera,size})=>{
   const group=root.current;if(!group)return;
   group.updateWorldMatrix(true,false);
   const {world,ray,closest}=vectors;
   const placed:{x:number;y:number}[]=[],f=fraction(),a=frame.positions,b=frame.nextPositions;
   wanted.forEach(({id,slot},i)=>{
     const anchor=group.children[i],button=buttons.current.get(id);if(!anchor||!button)return;
     const j=slot*3;
     anchor.position.set(a[j]+(b[j]-a[j])*f,a[j+1]+(b[j+1]-a[j+1])*f,a[j+2]+(b[j+2]-a[j+2])*f);
     world.copy(anchor.position).applyMatrix4(group.matrixWorld);
     ray.subVectors(world,camera.position);
     const t=Math.min(1,Math.max(0,-camera.position.dot(ray)/Math.max(ray.lengthSq(),1e-12)));
     const blocked=closest.copy(camera.position).addScaledVector(ray,t).lengthSq()<4;
     world.project(camera);
     const x=(world.x+1)*size.width/2,y=(1-world.y)*size.height/2;
     const visible=id!==selectedId&&!blocked&&camera.position.length()<35&&world.z>=-1&&world.z<=1&&x>4&&x<size.width-110&&y>10&&y<size.height-18&&
       placed.length<(size.width<600?3:6)&&!placed.some(p=>Math.abs(x-p.x)<113&&Math.abs(y-p.y)<25);
     button.hidden=!visible;
     if(visible)placed.push({x,y});
   });
 });
 return <group ref={root} name="orbit-destination-labels">{wanted.map(({id,name})=>
   <group key={id}><Html zIndexRange={[2,1]} style={{pointerEvents:'none'}}><button hidden className="orbit-destination-label" ref={node=>{if(node)buttons.current.set(id,node);else buttons.current.delete(id);}}
     aria-label={name+' uydusuna git'} onClick={()=>onSelect(id)}>{name}</button></Html></group>
 )}</group>;
}
