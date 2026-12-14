import { propagateBatch, propagateWindow } from '../data/satelliteBatch';
import type { SatelliteWorkerRequest } from '../data/satelliteBatch';
import type { SatelliteRecord } from '../data/satellites';
let records:SatelliteRecord[]=[];
self.onmessage=(event:MessageEvent<SatelliteWorkerRequest>)=>{
  if(event.data.records)records=event.data.records;
  const {at,horizon,generation}=event.data;
  if(horizon!==undefined){
    const window=propagateWindow(records,at,horizon);
    self.postMessage({...window,generation},{transfer:[window.positions.buffer,window.indices.buffer,window.nextPositions.buffer]});return;
  }
  const batch=propagateBatch(records,at);
  self.postMessage({...batch,generation},{transfer:[batch.positions.buffer,batch.indices.buffer]});
};
