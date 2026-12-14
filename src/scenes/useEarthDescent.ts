import {useEffect, useMemo, useRef} from 'react';
import {useFrame, useThree} from '@react-three/fiber';
import {Quaternion, Raycaster, Sphere, Vector2, Vector3, MathUtils} from 'three';
import {EARTH_RADIUS, vectorToLatLon} from '../data/coordinates';
import {spin} from '../lib/displayOrbit';
import type {FlightTime} from './FlightSatellites';

export interface EarthEntry { point?: [number,number,number] }
export interface Landing {lat:number; lon:number; zoom:number}
export function frostUniforms(){return {iceAge:{value:new Vector2(-1,0)},iceOrigin:{value:new Vector3(1,0,0)}};}
export type Frost=ReturnType<typeof frostUniforms>;
const up=new Vector3(0,1,0);

export function useEarthDescent(entry:EarthEntry|null,time:FlightTime,frost:Frost,onLand:(p:Landing)=>void){
  const {camera,size,invalidate,gl}=useThree();
  const flight=useRef<{start:number;duration:number;from:Vector3;to:Vector3;distance:number;orientation:Quaternion;landing:Landing}|null>(null);
  const temp=useMemo(()=>new Vector3(),[]),direction=useMemo(()=>new Quaternion(),[]);
  const land=useRef(onLand);land.current=onLand;
  useEffect(()=>{
    flight.current=null;frost.iceAge.value.x=-1;
    if(!entry)return;
    const ray=new Raycaster();ray.setFromCamera(new Vector2(0,0),camera);
    const point=entry.point?new Vector3(...entry.point):
      ray.ray.intersectSphere(new Sphere(new Vector3(),EARTH_RADIUS),new Vector3())??camera.position.clone();
    point.normalize();
    frost.iceOrigin.value.copy(point);
    const {lat,lon}=vectorToLatLon(point.clone().applyAxisAngle(up,-spin('earth',time.seconds)));
    const destinationAltitude=.043;
    const footprint=2*6371000*destinationAltitude*Math.tan(Math.PI*24/180)/EARTH_RADIUS;
    const zoom=MathUtils.clamp(Math.log2(156543.034*Math.cos(MathUtils.degToRad(lat))*size.height/footprint),3,12);
    flight.current={start:performance.now(),duration:matchMedia('(prefers-reduced-motion: reduce)').matches?180:2000,
      from:camera.position.clone().normalize(),distance:camera.position.length(),orientation:camera.quaternion.clone(),
      to:point,landing:{lat,lon,zoom}};
    invalidate();
    return ()=>{flight.current=null;frost.iceAge.value.x=-1;};
  },[entry,camera,frost,invalidate]);
  useFrame(()=>{
    const f=flight.current;if(!f)return;
    const progress=Math.min(1,(performance.now()-f.start)/f.duration);
    frost.iceAge.value.x=progress;
    const t=MathUtils.smootherstep(progress,.24,1);
    temp.lerpVectors(f.from,f.to,t).normalize();
    const startHeight=Math.max(.043,f.distance-EARTH_RADIUS);
    const altitude=startHeight*Math.pow(.043/startHeight,t);
    camera.position.copy(temp).multiplyScalar(EARTH_RADIUS+altitude);
    camera.lookAt(0,0,0);direction.copy(camera.quaternion);
    camera.quaternion.slerpQuaternions(f.orientation,direction,t);
    camera.updateMatrixWorld();
    gl.domElement.dataset.pose=camera.position.toArray().map(v=>v.toFixed(3)).join(',');
    if(progress===1){flight.current=null;frost.iceAge.value.x=-1;land.current(f.landing);}
    else invalidate();
  },-1);
}

