import { useEffect, useMemo, useRef, useState } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as T from 'three';

interface Tile {level:number; x:number; y:number; distance:number}
const span=(level:number)=>level===0?45:288/2**level;
const base='/surfaces/earth-tiles/';
const gibs='https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/BlueMarble_ShadedRelief_Bathymetry/default/500m/';
const key=(t:Tile)=>[t.level,t.y,t.x].join('/');
type CachedTile={promise:Promise<T.Texture>;map?:T.Texture;users:number;bytes:number};
const textureStore=new Map<string,CachedTile>();
function trimTiles(){
 let bytes=Array.from(textureStore.values()).reduce((sum,e)=>sum+e.bytes,0);
 for(const [url,e] of textureStore){
   if(bytes<=88*1024*1024 && textureStore.size<=64)break;
   if(e.users||!e.map)continue;
   textureStore.delete(url);bytes-=e.bytes;e.map.dispose();(e.map.image as ImageBitmap).close();
 }
}
function useTileMap(url:string|null){
 const {gl,invalidate}=useThree(),[loaded,setLoaded]=useState<{url:string;map:T.Texture}|null>(null);
 useEffect(()=>{
   if(!url || !url.startsWith('/surfaces/'))return;
   let alive=true,entry=textureStore.get(url);
   if(!entry){
     const pending:CachedTile={users:0,bytes:0,promise:fetch(url).then(r=>{if(!r.ok)throw Error();return r.blob();})
       .then(blob=>createImageBitmap(blob,{imageOrientation:'flipY',colorSpaceConversion:'none',premultiplyAlpha:'none'})).then(image=>{
         const map=new T.Texture(image);map.flipY=false;map.anisotropy=Math.min(8,gl.capabilities.getMaxAnisotropy());map.needsUpdate=true;
         pending.map=map;pending.bytes=image.width*image.height*5.34;trimTiles();return map;
       })};
     entry=pending;
   }
   textureStore.delete(url);textureStore.set(url,entry);entry.users++;
   entry.promise.then(map=>{if(alive){setLoaded({url,map});invalidate();}}).catch(()=>{if(textureStore.get(url)===entry)textureStore.delete(url);});
   return()=>{alive=false;entry.users--;trimTiles();};
 },[url,gl,invalidate]);
 return loaded?.url===url?loaded.map:null;
}
// The visible grid samples camera rays in Earth-local coordinates, including the limb and date line.
function selectTiles(cam:T.PerspectiveCamera,world:T.Matrix4,level:number,radius:number) {
  const ray=new T.Raycaster(),sphere=new T.Sphere(new T.Vector3(),radius),hit=new T.Vector3(),uv=new T.Vector2();
  const degrees=span(level), cols=Math.ceil(360/degrees),rows=Math.ceil(180/degrees), tiles=new Map<string,Tile>();
  for(let j=0;j<=8;j++)for(let i=0;i<=8;i++){
    uv.set(i/4-1,j/4-1);ray.setFromCamera(uv,cam);ray.ray.applyMatrix4(world);
    if(!ray.ray.intersectSphere(sphere,hit))continue;
    const lon=T.MathUtils.radToDeg(Math.atan2(-hit.z,hit.x)),lat=T.MathUtils.radToDeg(Math.asin(T.MathUtils.clamp(hit.y/radius,-1,1)));
    const cx=Math.min(cols-1,Math.floor((lon+180)/degrees)),cy=Math.min(rows-1,Math.floor((90-lat)/degrees));
    const margin=level===0?0:1;
    for(let dy=-margin;dy<=margin;dy++)for(let dx=-margin;dx<=margin;dx++){
      const y=cy+dy;if(y<0||y>=rows)continue;
      const x=(cx+dx+cols)%cols,t={level,x,y,distance:uv.lengthSq()+.22*(dx*dx+dy*dy)};
      const k=key(t);if(!tiles.has(k)||tiles.get(k)!.distance>t.distance)tiles.set(k,t);
    }
  }
  return Array.from(tiles.values()).sort((a,b)=>a.distance-b.distance).slice(0,24);
}
function Patch({tile,radius,shader,vertex,uniforms}:{tile:Tile;radius:number;shader:string;vertex:string;uniforms:Record<string,T.IUniform>}) {
  const s=span(tile.level),lon=-180+tile.x*s,lat=90-tile.y*s;
  const atlasX=Math.floor((lon+180)/45),atlasY=Math.floor((90-lat)/45);
  const hd='/surfaces/earth-hd/',suffix=atlasY+'-'+atlasX+'.webp';
  const bundledFine=tile.level===7&&tile.y>=20&&tile.y<=25&&((tile.x>=74&&tile.x<=81)||(tile.x>=89&&tile.x<=94));
  const sentinel='https://tiles.maps.eox.at/wms?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap&LAYERS=s2cloudless&SRS=EPSG:4326&WIDTH=512&HEIGHT=512&FORMAT=image/jpeg&STYLES=&BBOX=';
  const url=tile.level===0?hd+'day-'+suffix:tile.level===5?base+tile.y+'-'+tile.x+'.webp':tile.level>=8?sentinel+[lon,lat-s,lon+s,lat].join(','):bundledFine?base+key(tile)+'.webp':gibs+key(tile)+'.jpeg';
  const map=useTileMap(url),night=useTileMap(hd+'night-'+suffix);
  const nLevel=Math.min(tile.level,7),nSpan=span(nLevel),nx=Math.floor((lon+180)/nSpan),ny=Math.floor((90-lat)/nSpan);
  const nightUrl=tile.level>=5?'https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/VIIRS_Night_Lights/default/2016-01-01/500m/'+[nLevel,ny,nx].join('/')+'.png':null;
  const fineNight=useTileMap(nightUrl);
  const material=useMemo(()=>({...uniforms,surface:{value:map},night:fineNight||night?{value:fineNight||night}:uniforms.night,
   lightsOnly:{value:fineNight?1:0},
   nightRect:{value:fineNight?new T.Vector4(nx*nSpan/360,1-(ny+1)*nSpan/180,nSpan/360,nSpan/180):night?new T.Vector4(atlasX/8,1-(atlasY+1)/4,1/8,1/4):new T.Vector4(0,0,1,1)},
   tileRect:{value:new T.Vector4((lon+180)/360,(lat-s+90)/180,s/360,s/180)}}),[map,night,fineNight,nx,ny,nSpan,uniforms,lon,lat,s,atlasX,atlasY]);
  if(!map)return null;
  const order=tile.level||4,segments=tile.level===0?64:20;
  return <mesh name={'earth-tile-'+key(tile)} renderOrder={order}><sphereGeometry args={[radius*(1+(order-3)*.00010),segments,segments,(lon+180)*Math.PI/180,s*Math.PI/180,(90-lat)*Math.PI/180,s*Math.PI/180]}/>
    <shaderMaterial vertexShader={vertex} fragmentShader={shader} uniforms={material} polygonOffset polygonOffsetFactor={-order} polygonOffsetUnits={-order}/>
  </mesh>;
}
export function EarthDetail({radius,shader,vertex,uniforms}:{radius:number;shader:string;vertex:string;uniforms:Record<string,T.IUniform>}) {
 const group=useRef<T.Group>(null),[tiles,setTiles]=useState<Tile[]>([]),previous=useRef(''),last=useRef(-1);
 const inverse=useMemo(()=>new T.Matrix4(),[]);
 useFrame(({camera,clock})=>{
   if(!group.current||clock.elapsedTime-last.current<.32)return;last.current=clock.elapsedTime;
   group.current.updateWorldMatrix(true,false);inverse.copy(group.current.matrixWorld).invert();
   const altitude=camera.position.clone().applyMatrix4(inverse).length()/radius-1;
   const local=altitude<1.25?selectTiles(camera as T.PerspectiveCamera,inverse,5,radius):[];
   const fine=altitude<.55?selectTiles(camera as T.PerspectiveCamera,inverse,altitude<.35?7:6,radius):[];
   const globe=altitude<4.4?selectTiles(camera as T.PerspectiveCamera,inverse,0,radius).slice(0,10):[];
   const close=altitude<.20?selectTiles(camera as T.PerspectiveCamera,inverse,altitude<.09?9:8,radius).filter(t=>Math.abs(90-(t.y+.5)*span(t.level))<80):[];
   const next=globe.concat(local,fine,close);const signature=next.map(key).sort().join(';');
   if(signature!==previous.current){previous.current=signature;setTiles(next);}
 });
 return <group ref={group}>{tiles.map(tile=><Patch key={key(tile)} {...{tile,radius,shader,vertex,uniforms}}/>)}</group>;
}
