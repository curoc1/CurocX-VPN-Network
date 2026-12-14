import {byDestination} from '../data/flight';

// The flight atlas compresses interstellar distances. Interpolate logarithmically
// between the outer Solar System and the nearest stellar destination in that atlas.
const outerRadius=Math.hypot(...byDestination.pluto.position);
const starRadius=Math.hypot(...byDestination.proxima.position);
const outerLightYears=39.48/63241.077;
export function sceneRadiusForLightYears(ly:number){
 return outerRadius+(starRadius-outerRadius)*Math.log(ly/outerLightYears)/Math.log(4.2465/outerLightYears);
}
export const satelliteLimit=sceneRadiusForLightYears(.25);
export function satellitesInRange(distance:number){return distance<satelliteLimit;}
export function satelliteModelSize(id:string){return id==='25544'?.022:.012;}
// Use camera-space depth and CSS pixels, independent of display pixel ratio.
export function projectedPixels(length:number,depth:number,height:number,verticalProjection:number){
 return depth>0?length*height*verticalProjection/(2*depth):0;
}
export function cappedSatelliteLength(length:number,depth:number,height:number,projection:number,maxPixels:number){
 const pixels=projectedPixels(length,depth,height,projection);
 return pixels>maxPixels?length*maxPixels/pixels:length;
}
