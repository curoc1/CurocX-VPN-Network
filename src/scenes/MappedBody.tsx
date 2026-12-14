import {scenePosition} from '../lib/displayOrbit';
import type {FlightTime} from './FlightSatellites';
import type { Frost } from './useEarthDescent';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useFrame, useLoader, useThree } from '@react-three/fiber';
import { EarthDetail } from './EarthDetail';
import * as THREE from 'three';

export const mappedIds = new Set(['earth','moon','sun','mercury','venus','mars','jupiter','saturn','uranus','neptune']);
const maps = (id:string) => '/surfaces/' + id + '.webp';
const atmosphereVertex = `
 varying vec2 vUv; varying vec3 n; varying vec3 p;
 void main(){vUv=uv; p=(modelMatrix*vec4(position,1.)).xyz;
 n=normalize(mat3(modelMatrix)*normal); gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}
`;
const vertex = `
 varying vec3 localDir; varying vec2 vUv; varying vec3 n; varying vec3 p;
 uniform sampler2D heightMap;uniform float reliefScale;uniform float reliefZero;uniform vec4 tileRect;
 void main(){localDir=normal;vUv=uv;vec2 guv=tileRect.xy+uv*tileRect.zw;
 float h=(texture2D(heightMap,guv).r-reliefZero)*reliefScale;
 p=(modelMatrix*vec4(position+normal*h,1.)).xyz;n=normalize(mat3(modelMatrix)*normal);
 gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);}`;
const fragment = `
 varying vec3 localDir; varying vec2 vUv; varying vec3 n; varying vec3 p;
 uniform float lightsOnly;uniform sampler2D polarNorth;uniform sampler2D polarSouth;uniform sampler2D surface; uniform sampler2D night; uniform sampler2D clouds;
 uniform vec2 iceAge; uniform vec3 iceOrigin;
 uniform vec4 tileRect; uniform vec4 nightRect; uniform vec3 lightDirection; uniform float earth; uniform float star;
 void main(){
 vec3 normal=normalize(n); float light=dot(normal,normalize(lightDirection));
 vec3 base=texture2D(surface,vUv).rgb;
 float incidence=smoothstep(-.14,.89,light);
 vec3 color=base*(.038+incidence*.99);
 if(earth>.5){
 vec3 dir=normalize(localDir);
 float latitude=asin(clamp(dir.y,-1.,1.));
 // Use one polar surface across all meridians so partial longitude tiles
 // cannot leave a wedge at their common vertex.
 if(tileRect.z<.999 && abs(latitude)>radians(77.))discard;
 float longitude=atan(-dir.z,dir.x);
 vec2 globalUv=vec2(longitude/6.28318531+.5,latitude/3.14159265+.5);
 float u0=tileRect.x+.5*tileRect.z;
 globalUv.x+=floor(u0-globalUv.x+.5);
 vec2 patchUv=clamp((globalUv-tileRect.xy)/tileRect.zw,0.,1.);
 base=texture2D(surface,patchUv).rgb;
 float polar=smoothstep(radians(63.),radians(77.),abs(latitude));
 if(polar>0.){
   float sine=abs(dir.y),ecc=.08181919;
   float t=tan(.78539816-.5*abs(latitude))/pow((1.-ecc*sine)/(1.+ecc*sine),.5*ecc);
   bool north=dir.y>=0.;
   float meridian=longitude+(north?.78539816:0.);
   vec2 xy=(north?12330389.:12367396.)*t*vec2(sin(meridian),(north?-1.:1.)*cos(meridian));
   vec2 uv=.5+xy/6400000.;
   vec4 cap=north?texture2D(polarNorth,uv):texture2D(polarSouth,uv);
   polar*=cap.a;base=mix(base,cap.rgb,polar);
 }
 float cloud=texture2D(clouds,globalUv).r*(1.-polar);
 float darkness=1.-smoothstep(-.25,.12,light);
 float altitude=length(cameraPosition-p);
 float veil=mix(.31,.73,smoothstep(.22,2.,altitude));
 vec3 nightGround=.14*sqrt(max(base,vec3(0.)))*vec3(.65,.78,1.)+.035*base;
 color=mix(base*(.085+incidence*.93),nightGround,darkness);
 color=mix(color,vec3(.94,.97,1.)*(.052+incidence*.93),smoothstep(.15,.92,cloud)*veil);
 vec4 lamps=texture2D(night,clamp((globalUv-nightRect.xy)/nightRect.zw,0.,1.));
 float warm=smoothstep(.005,.09,max(lamps.r,lamps.g)-lamps.b);
 vec3 lampTone=mix(vec3(1.,.79,.56),vec3(1.,.95,.83),smoothstep(.3,.9,lamps.r));
 vec3 city=lightsOnly>.5?lamps.rgb*lamps.a*lampTone:lamps.rgb*mix(.10,1.,warm);
 color+=city*(1.-smoothstep(radians(72.),radians(77.),abs(latitude)))*darkness*(1.-.23*cloud)*.87;
 float rim=pow(1.-max(0.,dot(normal,normalize(cameraPosition-p))),3.6);
 color=mix(color,vec3(.19,.5,.92)*sqrt(max(dot(color,vec3(.25,.62,.13)),0.)),.27);
 color+=vec3(.04,.085,.16)*darkness*.45;
 color+=vec3(.14,.46,1.)*rim*(.46+.68*smoothstep(-.48,.72,light));
 if(iceAge.x>=0.){
   float dist=acos(clamp(dot(normal,iceOrigin),-1.,1.));
   float relief=dot(base,vec3(.3,.59,.11));
   float front=iceAge.x*6.8-dist+.09*(relief-.5);
   float cover=smoothstep(-.12,.09,front)*(1.-smoothstep(.48,.86,iceAge.x));
   vec3 ice=mix(vec3(.12,.37,.53),vec3(.86,.97,1.),clamp(.22+.76*relief+.26*cloud,0.,1.));
   color=mix(color,ice*(.46+.54*incidence),cover*.94);
   color+=vec3(.34,.7,.84)*(1.-smoothstep(.015,.10,abs(front)))*cover;
 }
 }
 if(star>.5)color=base*1.24;
 gl_FragColor=vec4(color,1.);
 }`;
export function MappedBody({id,radius=2,segments=72,frost,clock}:{clock?:FlightTime;id:string;radius?:number;segments?:number;frost?:Frost}) {
  const textures=useLoader(THREE.TextureLoader,id==='earth'?[maps(id),maps('earth-night'),maps('clouds'),'/terrain/earth.webp','/surfaces/earth-hd/polar-north.webp','/surfaces/earth-hd/polar-south.webp']:id==='moon'?[maps(id),'/terrain/moon.png']:[maps(id)]);
  const group=useRef<THREE.Group>(null), position=useMemo(()=>new THREE.Vector3(),[]);
  const [near,setNear]=useState(false),[detail,setDetail]=useState<THREE.Texture|null>(null);
  const {gl,invalidate}=useThree();
  useFrame(({camera})=>{
    if(id==='earth'||!group.current)return;
    const distance=camera.position.distanceTo(group.current.getWorldPosition(position))/radius;
    if(!near&&distance<3.4)setNear(true);else if(near&&distance>4.2)setNear(false);
  });
  useEffect(()=>{
    if(!near)return;
    let alive=true;
    const active=new THREE.TextureLoader().load('/surfaces/detail/'+id+'.webp',map=>{
      if(!alive){map.dispose();return;}
      map.anisotropy=Math.min(8,gl.capabilities.getMaxAnisotropy());
      setDetail(map);invalidate();
    });
    return ()=>{alive=false;active.dispose();setDetail(null);};
  },[near,id,gl,invalidate]);
  const uniforms=useMemo(()=>({lightsOnly:{value:0},polarNorth:{value:textures[4]??textures[0]},polarSouth:{value:textures[5]??textures[0]},heightMap:{value:id==='earth'?textures[3]:id==='moon'?textures[1]:textures[0]},reliefScale:{value:radius*(id==='earth'?.0027:id==='moon'?.026:0)},reliefZero:{value:id==='moon'?.5:0},iceAge:frost?.iceAge??{value:new THREE.Vector2(-1,0)},iceOrigin:frost?.iceOrigin??{value:new THREE.Vector3(1,0,0)},nightRect:{value:new THREE.Vector4(0,0,1,1)},tileRect:{value:new THREE.Vector4(0,0,1,1)},surface:{value:detail??textures[0]},night:{value:textures[1]??textures[0]},clouds:{value:textures[2]??textures[0]},
    earth:{value:Number(id==='earth')},star:{value:Number(id==='sun')},lightDirection:{value:new THREE.Vector3(.36,.52,.94).normalize()}}),[radius,frost,detail,id,textures[3],textures[0],textures[1],textures[2]]);
  useFrame(()=>{if(clock && group.current && id!=='sun'){
    scenePosition('sun',clock.seconds,uniforms.lightDirection.value).sub(group.current.getWorldPosition(position)).normalize();
  }});
  if(id==='earth'||id==='moon')segments=Math.max(segments,240);
  return <group ref={group}><mesh><sphereGeometry args={[radius,segments,Math.floor(segments/2)]}/><shaderMaterial uniforms={uniforms} vertexShader={vertex} fragmentShader={fragment}/></mesh>
    {id==='earth'&&<EarthDetail radius={radius} shader={fragment} vertex={vertex} uniforms={uniforms}/>}
    {id==='earth'&&<mesh><sphereGeometry args={[radius*1.021,segments,Math.floor(segments/2)]}/>
      <shaderMaterial transparent depthWrite={false} side={THREE.BackSide} blending={THREE.AdditiveBlending} vertexShader={atmosphereVertex}
        uniforms={uniforms} fragmentShader={`uniform vec3 lightDirection;varying vec3 n;varying vec3 p;void main(){
          vec3 N=normalize(n);float edge=exp(-4.8*abs(dot(N,normalize(cameraPosition-p))));
          float light=smoothstep(-.35,.7,dot(N,normalize(lightDirection)));
          gl_FragColor=vec4(.22,.55,1.,edge*(.10+1.10*light));}`}/></mesh>}
  </group>;
}
export function MappedRings({radius}:{radius:number}) {
  const texture=useLoader(THREE.TextureLoader,maps('ring'));
  return <mesh rotation={[-Math.PI/2,0,0]}><ringGeometry args={[radius*1.22,radius*2.31,144]}/>
    <shaderMaterial side={THREE.DoubleSide} transparent depthWrite={false}
      uniforms={{ring:{value:texture},r:{value:radius}}}
      vertexShader={`varying vec3 pos; void main(){pos=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`}
      fragmentShader={`varying vec3 pos; uniform sampler2D ring; uniform float r; void main(){
      float u=clamp((length(pos.xy)/r-1.22)/1.09,0.,1.); vec4 band=texture2D(ring,vec2(u,.5));
      gl_FragColor=vec4(band.rgb*.9,band.a*.91);}`}/>
  </mesh>;
}
