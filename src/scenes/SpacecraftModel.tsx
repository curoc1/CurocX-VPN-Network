import {useLayoutEffect,useMemo} from 'react';
import {useGLTF} from '@react-three/drei';
import {Box3,Group,Vector3} from 'three';
import type {SpacecraftModel} from '../data/spacecraft';

export function useSpacecraftModel(kind:SpacecraftModel){
 const {scene}=useGLTF('/models/'+kind+'.glb');
 return useMemo(()=>{
   const bounds=new Box3().setFromObject(scene,true);
   const extent=bounds.getSize(new Vector3());
   const centered=new Group();
   centered.position.copy(bounds.getCenter(new Vector3())).negate();
   centered.add(scene.clone(true));
   const unit=new Group();
   unit.scale.setScalar(1/Math.max(extent.x,extent.y,extent.z));
   unit.add(centered);
   return unit;
 },[scene]);
}
export function LoadSpacecraft({kind,templates}:{kind:SpacecraftModel;templates:Map<SpacecraftModel,Group>}){
 const model=useSpacecraftModel(kind);
 useLayoutEffect(()=>{templates.set(kind,model);return ()=>{templates.delete(kind);};},[kind,model,templates]);
 return null;
}
