import { useEffect, useMemo, useRef, useState } from 'react';
import { useFrame } from '@react-three/fiber';
import type { ThreeEvent } from '@react-three/fiber';
import { Html, Line } from '@react-three/drei';
import * as THREE from 'three';
import { getSatelliteHealth, getSatelliteOrbit, getSatellitePosition } from '../data/satellites';
import { recordAtPoint, satellitePositionVector } from '../data/satelliteBatch';
import type { SatelliteWorkerResult } from '../data/satelliteBatch';
import type { SatelliteRecord } from '../data/satellites';

export interface SatelliteLayerProps {
  archiveAt?:number;
  accent?:string;
  records:SatelliteRecord[];
  selectedId:string|null;
  onSelect:(id:string)=>void;
  reducedMotion?:boolean;
  onBatchCount?:(count:number|null)=>void;
}
const noRaycast=()=>undefined;

/** An illustrative bus / solar-array silhouette, never a claim of engineering fidelity. */
function Spacecraft({record,selected}:{record:SatelliteRecord;selected:boolean}) {
  const station=record.noradId===25544;
  const telescope=record.noradId===20580;
  const arrayColor=selected?'#34529b':'#293d71';
  return <group>
    <mesh rotation={telescope?[Math.PI/2,0,0]:[0,0,0]} raycast={noRaycast}>
      {telescope?<cylinderGeometry args={[.48,.48,2,12]}/>:<boxGeometry args={[station?2.8:.85,station?.22:.9,station?.28:.7]}/>}
      <meshStandardMaterial color="#d5dcdf" metalness={.72} roughness={.34}/>
    </mesh>
    {!station&&!telescope&&<group>
      <mesh position={[0,.48,0]} raycast={noRaycast}><cylinderGeometry args={[.43,.38,.14,8]}/><meshStandardMaterial color="#c99a54" metalness={.66} roughness={.44}/></mesh>
      <mesh position={[0,.75,0]} raycast={noRaycast}><cylinderGeometry args={[.025,.04,.45,8]}/><meshStandardMaterial color="#dadfe5"/></mesh>
      <mesh position={[0,.94,0]} rotation={[.28,0,0]} raycast={noRaycast}><sphereGeometry args={[.38,24,10,0,Math.PI*2,Math.PI*.56,Math.PI*.33]}/><meshStandardMaterial color="#e2d9be" side={THREE.DoubleSide} metalness={.4}/></mesh>
    </group>}
    {station&&<mesh rotation={[0,0,Math.PI/2]} raycast={noRaycast}><cylinderGeometry args={[.24,.24,1.4,10]}/><meshStandardMaterial color="#e0e4df" metalness={.45} roughness={.5}/></mesh>}
    {(station?[-1.1,-.5,.5,1.1]:[-1,1]).map((x,index)=><group key={index} position={[station?x:x*1.3,0,0]}>
      <mesh position={[0,station?.74:0,0]} raycast={noRaycast}><boxGeometry args={[station?.42:1.45,station?1.2:.8,.04]}/><meshStandardMaterial color={arrayColor} metalness={.6} roughness={.34}/></mesh>
      {station&&<mesh position={[0,-.74,0]} raycast={noRaycast}><boxGeometry args={[.42,1.2,.04]}/><meshStandardMaterial color={arrayColor} metalness={.6} roughness={.34}/></mesh>}
      {!station&&[-.52,-.26,0,.26,.52].map(x=><mesh key={x} position={[x,0,.029]} raycast={noRaycast}><boxGeometry args={[.012,.8,.008]}/><meshBasicMaterial color="#aab7ca"/></mesh>)}
      {[-.3,0,.3].map(y=><mesh key={y} position={[0,(station?.74:0)+y,.027]} raycast={noRaycast}><boxGeometry args={[station?.42:1.45,.018,.008]}/><meshBasicMaterial color="#a3bfd0" transparent opacity={.7}/></mesh>)}
    </group>)}
    {!station&&<mesh position={[0,0,.65]} rotation={[Math.PI/2,0,0]} raycast={noRaycast}><coneGeometry args={[.42,.22,16,1,true]}/><meshStandardMaterial color="#e4dbbb" side={THREE.DoubleSide} metalness={.45} roughness={.5}/></mesh>}
  </group>;
}

function OrbitObject({record,selected,onSelect,date,archiveAt}:{record:SatelliteRecord;selected:boolean;onSelect:(id:string)=>void;date:Date;archiveAt?:number}) {
  const group=useRef<THREE.Group>(null);
  const body=useRef<THREE.Group>(null);
  const reticle=useRef<THREE.Group>(null);
  const pointer=useRef<{x:number;y:number}|null>(null);
  const lastUpdate=useRef(-Infinity);
  const [hovered,setHovered]=useState(false);
  const scale=record.orbitClass==='LEO'?.063:record.orbitClass==='MEO'?.18:.3;
  const position=useMemo(()=>getSatellitePosition(record,date),[record,date]);
  const initial=useMemo(()=>position?satellitePositionVector(position):new THREE.Vector3(),[position]);
  useFrame(({clock,camera})=>{
    if(!group.current)return;
    if(clock.elapsedTime-lastUpdate.current>=1){
      lastUpdate.current=clock.elapsedTime;
      const latest=getSatellitePosition(record,new Date(archiveAt??Date.now()));
      group.current.visible=!!latest;
      if(latest){group.current.position.copy(satellitePositionVector(latest));body.current?.lookAt(0,0,0);}
    }
    if(reticle.current)reticle.current.quaternion.copy(camera.quaternion);
  });
  const select=(event:ThreeEvent<MouseEvent>)=>{
    event.stopPropagation();
    const start=pointer.current;pointer.current=null;
    if(!start||event.delta>6||Math.hypot(event.nativeEvent.clientX-start.x,event.nativeEvent.clientY-start.y)>6)return;
    onSelect(record.id);
  };
  if(!position)return null;
  return <group ref={group} position={initial} name={`satellite-${record.id}`}>
    <group ref={body} scale={scale}><Spacecraft record={record} selected={selected}/></group>
    <group ref={reticle}>
      {(selected||hovered)&&<mesh raycast={noRaycast}><ringGeometry args={[scale*2.25,scale*2.29,48]}/><meshBasicMaterial color={selected?'#d4eff3':'#92b5c1'} transparent opacity={.65} side={THREE.DoubleSide} depthWrite={false}/></mesh>}
      {selected&&[0,1,2,3].map(i=><mesh key={i} position={[Math.cos(i*Math.PI/2)*scale*2.6,Math.sin(i*Math.PI/2)*scale*2.6,0]} rotation={[0,0,i*Math.PI/2]} raycast={noRaycast}><planeGeometry args={[scale*.42,scale*.04]}/><meshBasicMaterial color="#d5eeee" side={THREE.DoubleSide}/></mesh>)}
    </group>
    <mesh onPointerDown={event=>{event.stopPropagation();pointer.current={x:event.nativeEvent.clientX,y:event.nativeEvent.clientY};}} onClick={select} onPointerOver={event=>{event.stopPropagation();setHovered(true);}} onPointerOut={()=>setHovered(false)}>
      <sphereGeometry args={[scale*2.8,10,8]}/><meshBasicMaterial transparent opacity={0} colorWrite={false} depthWrite={false}/>
    </mesh>
    {selected&&<Html position={[0,scale*3.4,0]} center occlude zIndexRange={[10,2]} style={{pointerEvents:'none'}}><div className="satellite-scene-tag"><small>ESTIMATED · SGP4</small><strong>{record.name}</strong><span>NORAD {record.noradId}</span></div></Html>}
  </group>;
}

function PredictedOrbit({record,selected,date}:{record:SatelliteRecord;selected:boolean;date:Date}) {
  const points=useMemo(()=>getSatelliteOrbit(record,date,96).map(satellitePositionVector),[record,date]);
  const health=getSatelliteHealth(record,date);
  const color=health.state==='stale'?'#d5c395':record.orbitClass==='LEO'?'#c1e1e7':record.orbitClass==='MEO'?'#d6c9a6':'#c5bddb';
  if(points.length<2)return null;
  return <group name={`predicted-orbit-${record.id}`}>
    {selected&&<Line points={points} color={color} transparent opacity={.055} lineWidth={5} depthWrite={false} raycast={noRaycast}/>}
    {[0,1,2,3].filter(index=>points.length>index*24+1).map(index=><Line key={index} points={points.slice(index*24,index*24+25)} color={color} transparent opacity={selected?[.9,.66,.42,.23][index]:.2} lineWidth={selected?1.25:.65} depthWrite={false} raycast={noRaycast}/>)}
  </group>;
}

export default function SatelliteLayer({records,selectedId,onSelect,reducedMotion=false,onBatchCount,archiveAt,accent="#ffffff"}:SatelliteLayerProps) {
  const [date,setDate]=useState(()=>new Date());
  const [batch,setBatch]=useState<{records:SatelliteRecord[];result:SatelliteWorkerResult}|null>(null);
  const generation=useRef(0);
  useEffect(()=>{if(archiveAt!==undefined)return;const timer=setInterval(()=>setDate(new Date()),30000);return()=>clearInterval(timer);},[archiveAt]);
  useEffect(()=>{
    const current=++generation.current;
    setBatch(null);onBatchCount?.(records.length?null:0);
    if(!records.length)return;
    let worker:Worker;
    try{worker=new Worker(new URL('../workers/satellites.worker.ts',import.meta.url),{type:'module'});}
    catch{return;}
    let busy=false,loaded=false;
    const update=()=>{
      if(document.hidden||busy||(archiveAt!==undefined&&loaded))return;
      busy=true;
      worker.postMessage({records:loaded?undefined:records,at:archiveAt??Date.now(),generation:current});loaded=true;
    };
    worker.onmessage=(event:MessageEvent<SatelliteWorkerResult>)=>{
      busy=false;
      if(event.data.generation!==generation.current)return;
      setBatch({records,result:event.data});onBatchCount?.(event.data.indices.length);
    };
    worker.onerror=()=>{setBatch(null);onBatchCount?.(null);worker.terminate();};
    update();const timer=archiveAt===undefined?setInterval(update,10000):undefined;
    document.addEventListener('visibilitychange',update);
    return()=>{generation.current++;clearInterval(timer);document.removeEventListener('visibilitychange',update);worker.terminate();};
  },[records,onBatchCount,archiveAt]);
  const current=batch?.records===records?batch.result:null;
  const selected=records.find(record=>record.id===selectedId);
  const displayedDate=archiveAt===undefined?date:new Date(archiveAt);
  return <group name="celestrak-estimated-satellites">
    {current&&current.positions.length>0&&<points onClick={event=>{
      if(event.delta>6||event.index===undefined)return;
      const record=recordAtPoint(records,current,event.index);
      if(record){event.stopPropagation();onSelect(record.id);}
    }}>
      <bufferGeometry key={current.at}><bufferAttribute attach="attributes-position" args={[current.positions,3]}/></bufferGeometry>
      <pointsMaterial color={accent} size={1.65} sizeAttenuation={false} transparent opacity={.8} depthWrite={false}/>
    </points>}
    {selected&&<group key={selected.id}><PredictedOrbit record={selected} selected date={displayedDate}/><OrbitObject record={selected} selected onSelect={onSelect} date={displayedDate} archiveAt={archiveAt}/></group>}
  </group>;
}
