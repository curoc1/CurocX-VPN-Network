import {useEffect,useMemo,useState} from 'react'
import {BufferGeometry,Line,LineBasicMaterial,Vector3} from 'three'
import {getSatelliteOrbit,type SatelliteRecord} from '../data/satellites'
import {satellitePositionVector} from '../data/satelliteBatch'
import {orbitNow,type FlightTime} from './FlightSatellites'
function Stroke({points,color,opacity=.55}:{points:Vector3[];color:string;opacity?:number}){
 const line=useMemo(()=>new Line(new BufferGeometry().setFromPoints(points),new LineBasicMaterial({color,transparent:true,opacity,depthWrite:false})),[points,color,opacity]);
 useEffect(()=>()=>{line.geometry.dispose();line.material.dispose()},[line]);return <primitive object={line} raycast={()=>{}}/>;
}
function ring(radius:number,height=0){
 return Array.from({length:193},(_,i)=>{const a=i*Math.PI/96;return new Vector3(radius*Math.cos(a),height,radius*Math.sin(a))});
}
export function SatellitePath({row,time}:{row:SatelliteRecord;time:FlightTime}){
 const [tick,refresh]=useState(0);
 useEffect(()=>{
   if(time.archive!==undefined)return;
   const id=setInterval(()=>refresh(v=>v+1),30000);
   return()=>clearInterval(id);
 },[time.archive]);
 const points=useMemo(()=>getSatelliteOrbit(row,new Date(orbitNow(time)),120).map(satellitePositionVector),[row,time,tick]);
 return points.length>1?<Stroke points={points} color="#96e7ec"/>:null;
}

const equator=ring(2.016),axis=[new Vector3(0,-2.62,0),new Vector3(0,2.62,0)]
export function EarthGrid(){
 return <><Stroke points={equator} color="#83d7e6"/><Stroke points={axis} color="#c0cbd4"/></>
}
