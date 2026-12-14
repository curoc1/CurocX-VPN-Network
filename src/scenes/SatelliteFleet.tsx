import {Suspense,useMemo,useRef,useState} from 'react';
import {useFrame,type ThreeEvent} from '@react-three/fiber';
import {useGLTF} from '@react-three/drei';
import {DynamicDrawUsage,InstancedMesh,Matrix4,Mesh,Object3D,Vector3} from 'three';
import {Frustum,Group,Sphere} from 'three';
import {spacecraftModel,type SpacecraftModel} from '../data/spacecraft';
import {LoadSpacecraft} from './SpacecraftModel';
import type {SatelliteRecord} from '../data/satellites';
import {cappedSatelliteLength,projectedPixels,satelliteModelSize} from '../lib/satelliteRange';
import type {OrbitFrame} from './FlightSatellites';

function useFleetGeometry(url:string){
 const {scene}=useGLTF(url);
 return useMemo(()=>{
   let mesh:Mesh|undefined;
   scene.traverse(object=>{if(!mesh&&object instanceof Mesh)mesh=object;});
   if(!mesh)throw Error('Uydu modeli okunamadı.');
   return mesh.geometry;
 },[scene]);
}

export function SatelliteFleet({frame,records,selectedId,group,fraction,onSelect}:{
 frame:OrbitFrame;records:SatelliteRecord[];selectedId:string|null;group:React.RefObject<Group|null>;
 fraction:()=>number;onSelect:(id:string)=>void;
}){
 const detailed=useFleetGeometry('/models/aqua-fleet.glb');
 const distant=useFleetGeometry('/models/aqua-fleet-distant.glb');
 const nearMesh=useRef<InstancedMesh>(null),farMesh=useRef<InstancedMesh>(null);
 const detail=useRef<Group>(null);
 const close=useMemo(()=>({templates:new Map<SpacecraftModel,Group>(),pools:new Map<SpacecraftModel,Group[]>(),
   used:new Map<SpacecraftModel,number>(),requested:new Set<SpacecraftModel>(),frustum:new Frustum(),vp:new Matrix4(),sphere:new Sphere()}),[]);
 const [kinds,setKinds]=useState<SpacecraftModel[]>([]);
 const view=useMemo(()=>new Matrix4(),[]);
 const scaled=useMemo(()=>({matrix:new Matrix4(),scale:new Vector3()}),[]);
 const transforms=useMemo(()=>{
   const transform=new Object3D();
   return Array.from(frame.indices,(index,k)=>{
     const size=satelliteModelSize(records[index].id);
     transform.position.fromArray(frame.positions,k*3);
     transform.lookAt(0,0,0);
     transform.rotateZ((index%17)*.3696);
     transform.rotateX(.52);
     transform.updateMatrix();
     return {kind:spacecraftModel(records[index]),size,matrix:transform.matrix.clone()} as const;
   });
 },[frame,records]);
 const ids=useMemo(()=>[new Uint32Array(frame.indices.length),new Uint32Array(frame.indices.length)],[frame.indices.length]);
 useFrame(({camera,size})=>{
   const near=nearMesh.current,far=farMesh.current,parent=group.current;
   if(!near||!far||!parent)return;
   parent.updateWorldMatrix(true,false);
   const v=view.multiplyMatrices(camera.matrixWorldInverse,parent.matrixWorld).elements;
   close.frustum.setFromProjectionMatrix(close.vp.multiplyMatrices(camera.projectionMatrix,view));
   close.used.clear();
   let newKind=false;
   const f=fraction(),a=frame.positions,b=frame.nextPositions;
   const projection=camera.projectionMatrix.elements[5];
   near.count=far.count=0;
   for(let k=0;k<transforms.length;k++){
     const index=frame.indices[k];
     if(records[index].id===selectedId)continue;
     const j=k*3,x=a[j]+(b[j]-a[j])*f,y=a[j+1]+(b[j+1]-a[j+1])*f,z=a[j+2]+(b[j+2]-a[j+2])*f;
     const depth=-(v[2]*x+v[6]*y+v[10]*z+v[14]);
     const {size:baseLength,matrix,kind}=transforms[k];
     const length=cappedSatelliteLength(baseLength,depth,size.height,projection,13);
     const positioned=scaled.matrix.copy(matrix).scale(scaled.scale.setScalar(length)).setPosition(x,y,z);
     const pixels=projectedPixels(length,depth,size.height,projection);
     if(pixels>=10&&detail.current){
       close.sphere.center.set(x,y,z);
       close.sphere.radius=length;
       if(close.frustum.intersectsSphere(close.sphere)){
         const template=close.templates.get(kind);
         if(template){
           let pool=close.pools.get(kind);
           if(!pool){pool=[];close.pools.set(kind,pool);}
           const used=close.used.get(kind)??0;
           let craft=pool[used];
           if(!craft){
             craft=new Group();craft.matrixAutoUpdate=false;craft.add(template.clone(true));
             pool.push(craft);detail.current.add(craft);
           }
           craft.userData.norad=records[index].id;craft.name='close-'+kind;
           craft.visible=true;craft.matrix.copy(positioned);craft.matrixWorldNeedsUpdate=true;
           close.used.set(kind,used+1);
           continue;
         }
         if(!close.requested.has(kind)){close.requested.add(kind);newKind=true;}
       }
     }
     const level=pixels>=2?0:1;
     const mesh=level===0?near:far;
     ids[level][mesh.count]=index;
     mesh.setMatrixAt(mesh.count++,positioned);
   }
   for(const [kind,pool] of close.pools){
     for(let i=close.used.get(kind)??0;i<pool.length;i++)pool[i].visible=false;
   }
   if(newKind)setKinds([...close.requested]);
   for(const mesh of [near,far]){
     mesh.instanceMatrix.needsUpdate=true;
     mesh.boundingSphere=null;
   }
 });
 function select(e:ThreeEvent<MouseEvent>,level:number){
   if(e.delta>=5||e.instanceId===undefined)return;
   const row=records[ids[level][e.instanceId]];
   if(row){e.stopPropagation();onSelect(row.id);}
 }
 return <><group ref={detail} dispose={null} name="detailed-spacecraft" onClick={e=>{
   if(e.delta>=5)return;
   let object:Object3D|null=e.object;
   while(object&&object!==detail.current){
     if(!object.visible)return;
     if(object.userData.norad){e.stopPropagation();onSelect(object.userData.norad);return;}
     object=object.parent;
   }
 }}>
   {kinds.map(kind=><Suspense key={kind} fallback={null}><LoadSpacecraft kind={kind} templates={close.templates}/></Suspense>)}
 </group>{[detailed,distant].map((geometry,level)=>
   <instancedMesh key={geometry.uuid} ref={level===0?nearMesh:farMesh} args={[geometry,undefined,frame.indices.length]}
     count={0} name={level===0?'colored-orbiting-models':'colored-distant-models'} frustumCulled={false}
     onUpdate={mesh=>mesh.instanceMatrix.setUsage(DynamicDrawUsage)} onClick={e=>select(e,level)}>
     <meshStandardMaterial vertexColors roughness={.78} metalness={.12}/>
   </instancedMesh>
 )}</>;
}
