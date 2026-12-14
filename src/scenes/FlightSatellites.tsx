import OrbitLabels from './OrbitLabels';
import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import {useSpacecraftModel} from './SpacecraftModel';
import {spacecraftModel} from '../data/spacecraft';
import * as T from 'three';
import { getSatellitePosition, type SatelliteRecord } from '../data/satellites';
import { satellitePositionVector, satelliteWindowFraction } from '../data/satelliteBatch';
import type { SatelliteWindow, SatelliteWorkerResult } from '../data/satelliteBatch';
import { SatelliteFleet } from './SatelliteFleet';
import { cappedSatelliteLength, satelliteModelSize, satellitesInRange } from '../lib/satelliteRange';

export interface FlightTime {seconds:number; origin:number; archive?:number}
export function orbitNow(time:FlightTime){return time.archive??Date.now();}
export function satellitePoint(row:SatelliteRecord,time:FlightTime,out:T.Vector3){
  const p=getSatellitePosition(row,new Date(orbitNow(time)));
  if(!p)return false;
  out.copy(satellitePositionVector(p));return true;
}
function Craft({record,time,onSelect}:{record:SatelliteRecord;time:FlightTime;onSelect:(id:string)=>void}){
  const template=useSpacecraftModel(spacecraftModel(record));
  const model=useMemo(()=>template.clone(true),[template]);
  const group=useRef<T.Group>(null);
  const cameraPoint=useMemo(()=>new T.Vector3(),[]);
  useFrame(({camera,size})=>{
    const craft=group.current;
    if(!craft)return;
    craft.visible=satellitePoint(record,time,craft.position);
    if(!craft.visible)return;
    const depth=-craft.getWorldPosition(cameraPoint).applyMatrix4(camera.matrixWorldInverse).z;
    const length=cappedSatelliteLength(satelliteModelSize(record.id),depth,size.height,camera.projectionMatrix.elements[5],18);
    craft.scale.setScalar(length);
    craft.lookAt(0,0,0);
  });
  return <group ref={group} visible={false} name={'spacecraft-model-'+record.id} onClick={e=>{if(e.delta<5){e.stopPropagation();onSelect(record.id);}}}><primitive object={model}/></group>;
}
export type OrbitFrame=SatelliteWorkerResult & SatelliteWindow;
const vertex=`attribute vec3 endpoint;uniform float fraction;uniform float dotSize;void main(){gl_Position=projectionMatrix*modelViewMatrix*vec4(mix(position,endpoint,fraction),1.);gl_PointSize=dotSize;}`;
const fragment=`uniform vec3 tint;void main(){float d=length(gl_PointCoord-.5);if(d>.5)discard;gl_FragColor=vec4(tint,.86);}`;
type LayerProps={records:SatelliteRecord[];selectedId:string|null;time:FlightTime;onSelect:(id:string)=>void;onCount:(n:number|null)=>void;accent:string};
export default function FlightSatellites({records,selectedId,time,onSelect,onCount,accent}:LayerProps){
  const initialCamera=useThree(s=>s.camera);
  const [inside,setInside]=useState(()=>satellitesInRange(initialCamera.position.length()));
  const [batch,setBatch]=useState<{frame:OrbitFrame;records:SatelliteRecord[];archive?:number}|null>(null);
  const frame=batch?.records===records&&batch.archive===time.archive?batch.frame:null;
  const group=useRef<T.Group>(null);
  const {gl}=useThree();
  const u=useMemo(()=>({fraction:{value:0},tint:{value:new T.Color(accent)},dotSize:{value:2.0*gl.getPixelRatio()}}),[gl,accent]);
  useEffect(()=>{
    setBatch(null);onCount(records.length?null:0);if(!records.length)return;
    let w:Worker;
    try { w=new Worker(new URL('../workers/satellites.worker.ts',import.meta.url),{type:'module'}); }
    catch { return; }
    const archive=time.archive;
    let busy=false,sent=false,alive=true;
    const update=()=>{
      if(!alive||busy||document.hidden||(archive!==undefined&&sent))return;
      busy=true;
      w.postMessage({records:sent?undefined:records,at:orbitNow(time),horizon:archive===undefined?6500:0,generation:1});
      sent=true;
    };
    w.onmessage=(event:MessageEvent<OrbitFrame>)=>{
      if(!alive)return;
      busy=false;
      setBatch({frame:event.data,records,archive});
      onCount(event.data.indices.length);
    };
    w.onerror=()=>{alive=false;setBatch(null);onCount(null);w.terminate();};
    update();
    const timer=archive===undefined?setInterval(update,5000):undefined;
    document.addEventListener('visibilitychange',update);
    return()=>{alive=false;w.terminate();clearInterval(timer);document.removeEventListener('visibilitychange',update);};
  },[records,time,time.archive,onCount]);
  const selected=useMemo(()=>records.find(r=>r.id===selectedId),[records,selectedId]);
  useFrame(({camera})=>{
    const inRange=satellitesInRange(camera.position.length());if(inRange!==inside)setInside(inRange);
    u.fraction.value=frame?satelliteWindowFraction(frame,orbitNow(time)):0;
  },-1);
  return <group ref={group} name="flight-satellites">
    {!inside&&frame&&<points name="distant-satellite-positions" frustumCulled={false} onClick={e=>{if(e.delta<5&&e.index!==undefined){const row=records[frame.indices[e.index]];if(row){e.stopPropagation();onSelect(row.id);}}}}>
      <bufferGeometry key={frame.at}><bufferAttribute attach="attributes-position" args={[frame.positions,3]}/><bufferAttribute attach="attributes-endpoint" args={[frame.nextPositions,3]}/></bufferGeometry>
      <shaderMaterial uniforms={u} vertexShader={vertex} fragmentShader={fragment} transparent depthWrite={false}/>
    </points>}
    {inside&&frame&&<OrbitLabels selectedId={selectedId} frame={frame} records={records} fraction={()=>u.fraction.value} onSelect={onSelect}/>}
    {inside&&frame&&<Suspense fallback={null}><SatelliteFleet frame={frame} records={records} selectedId={selectedId}
      group={group} fraction={()=>u.fraction.value} onSelect={onSelect}/></Suspense>}
    {inside&&selected&&<Suspense fallback={null}><Craft record={selected} time={time} onSelect={onSelect}/></Suspense>}
  </group>;
}
