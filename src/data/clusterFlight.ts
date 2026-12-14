import {Euler,Vector3} from 'three';
import catalog from './galacticClusters.json';
export const clusterOrientation = new Euler(.24,.23,.16);
export const clusterCenters = catalog.map(row => new Vector3(Number(row[2]),Number(row[3]),Number(row[4])).divideScalar(15));
export const clusterNames = catalog.map(row => row[1] ? row[0]+' · '+row[1] : String(row[0]));
export function clusterIndex(id:string){
 const match=/^cluster\/(\d+)$/.exec(id);
 const index=match?Number(match[1]):-1;
 return index<catalog.length?index:-1;
}
