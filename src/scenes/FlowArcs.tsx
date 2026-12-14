import {Sphere,Vector3} from 'three'
import {findCountryAt,vectorToLatLon} from '../data/geography'
const earth=new Sphere(new Vector3(),2)
import {useMemo,useRef} from 'react';
import {useFrame} from '@react-three/fiber';
import {Line} from '@react-three/drei';
import type {Line2} from 'three-stdlib';
import type {Snapshot} from '../data/netflow';
import {distanceCircle,flowRoutes,type FlowRoute} from '../lib/flowRoutes';

function RouteLine({route,accent,selected,playing,onPick}:{route:FlowRoute;accent:string;selected:boolean;playing:boolean;onPick:(name:string)=>void}){
 const stroke=useRef<Line2>(null),elapsed=useRef(0);
 const length=useMemo(()=>route.points.reduce((n,p,i)=>n+(i?p.distanceTo(route.points[i-1]):0),0),[route.points]);
 useFrame((_,delta)=>{
   if(playing)elapsed.current+=Math.min(.2,delta);
   if(stroke.current)stroke.current.material.dashOffset=-length*((elapsed.current*route.rate+route.phase)%1);
 });
 return <group>
   <points position={route.points.at(-1)} onClick={e=>{if(e.delta<5){e.stopPropagation();onPick(route.country)}}}>
    <bufferGeometry><bufferAttribute attach="attributes-position" args={[new Float32Array(3),3]}/></bufferGeometry>
    <pointsMaterial color="#eefaff" size={selected?3:2} sizeAttenuation={false} transparent opacity={.88} depthWrite={false}/>
   </points>
   <Line points={route.points} color={accent} lineWidth={selected?1.4:.8} transparent opacity={selected?.78:.4} depthWrite={false}
     onClick={e=>{if(e.delta>=5)return
      const hit=e.ray.intersectSphere(earth,new Vector3())
      if(hit){
       const pos=vectorToLatLon(hit)
       if(findCountryAt(pos.lat,pos.lon))return
      }
      e.stopPropagation();onPick(route.country)}}/>
   <Line ref={stroke} points={route.points} color={accent==='#ffffff'?'#a0f5ff':accent} lineWidth={selected?1.7:1.05} opacity={.75} dashed dashSize={length*.15} gapSize={length*.85}
     renderOrder={5} transparent depthWrite={false} raycast={()=>{}}/>
 </group>;
}
export default function FlowArcs({data,accent,selected,onPick,playing,focusPoint}:{data:Snapshot;focusPoint?:Snapshot["origin"];accent:string;selected:string|null;onPick:(name:string)=>void;playing:boolean}){
 const routes=useMemo(()=>flowRoutes(data),[data]);
 const ring=useMemo(()=>focusPoint?distanceCircle(focusPoint):null,[focusPoint])
 return <group name="netflow-routes">
 {ring&&<Line points={ring} lineWidth={1.4} color="#f4da92" transparent opacity={.92} depthWrite={false} raycast={()=>{}}/>}{routes.map(route=><RouteLine key={route.key} route={route} accent={accent} selected={selected===route.country} onPick={onPick} playing={playing}/>)}</group>;
}
