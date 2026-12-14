import { EARTH_RADIUS, latLonToVector } from './coordinates';
import { getSatellitePosition } from './satellites';
import type { SatellitePosition, SatelliteRecord } from './satellites';
export interface SatelliteBatch { positions:Float32Array; indices:Uint32Array; at:number }
export interface SatelliteWindow extends SatelliteBatch { nextPositions:Float32Array; horizon:number }

/** Project an Earth-fixed SGP4 subpoint onto the spherical display globe. */
export function satellitePositionVector(point: SatellitePosition) {
  return latLonToVector(point.lat,point.lon,EARTH_RADIUS*(1+point.altitudeKm/6371));
}

/** Compact output retains source indices when invalid/expired records are omitted. */
export function propagateBatch(records:SatelliteRecord[],at:number):SatelliteBatch {
  const positions=new Float32Array(records.length*3),indices=new Uint32Array(records.length);
  const date=new Date(at);let count=0;
  for(let index=0;index<records.length;index++){
    const point=getSatellitePosition(records[index],date);
    if(!point)continue;
    satellitePositionVector(point).toArray(positions,count*3);
    indices[count++]=index;
  }
  return {positions:positions.slice(0,count*3),indices:indices.slice(0,count),at};
}
/** Pair endpoints by catalog index because an object can expire during the window. */
export function propagateWindow(records:SatelliteRecord[],at:number,horizon:number):SatelliteWindow {
  const start = propagateBatch(records, at);
  const nextPositions = start.positions.slice();
  if (horizon > 0) {
    const end = propagateBatch(records, at + horizon);
    let endIndex = 0;
    for (let i=0;i<start.indices.length;i++) {
      while (endIndex<end.indices.length && end.indices[endIndex]<start.indices[i]) endIndex++;
      if (end.indices[endIndex]===start.indices[i]) nextPositions.set(end.positions.subarray(endIndex*3,endIndex*3+3),i*3);
    }
  }
  return {...start,nextPositions,horizon};
}

export function satelliteWindowFraction(frame: Pick<SatelliteWindow,'at'|'horizon'>, now: number): number {
  return frame.horizon > 0 ? Math.max(0, Math.min(1, (now-frame.at)/frame.horizon)) : 0;
}

export function recordAtPoint(records:SatelliteRecord[],batch:SatelliteBatch,index:number):SatelliteRecord|null {
  return Number.isInteger(index)&&index>=0&&index<batch.indices.length?records[batch.indices[index]]??null:null;
}
export interface SatelliteWorkerRequest { horizon?:number; records?:SatelliteRecord[]; at:number; generation:number }
export interface SatelliteWorkerResult extends SatelliteBatch { generation:number }
