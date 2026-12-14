import {it,expect} from 'vitest'
import {distanceCircle,flowRoutes} from './flowRoutes'
import {latLonToVector} from '../data/coordinates'
import {connections} from '../studio/Layers'
it('keeps the entire 50 km scale at geodesic distance, including near the date line and pole',()=>{
 for(const center of [{lat:0,lon:0},{lat:89.98,lon:179.98},{lat:-28,lon:179.99}]){
  const normal=latLonToVector(center.lat,center.lon)
  const ring=distanceCircle(center)
  for(const p of ring) expect(normal.angleTo(p)*6371).toBeCloseTo(50,6)
  expect(ring[0].distanceTo(ring[96])).toBeLessThan(1e-10)
 }
})
it('draws two distinct targets inside one country and no invented origin',()=>{
 const rows=[1,2].map(lon=>({code:'FR',count:1,point:{lat:46,lon}}))
 expect(flowRoutes(connections(rows,null))).toHaveLength(0)
 expect(flowRoutes(connections(rows,{lat:12,lon:48}))).toHaveLength(2)
})
