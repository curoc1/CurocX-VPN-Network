export type XY={x:number;y:number}
export const averageSeconds=(duration:number)=>Math.max(5,Math.round(duration/20))

// Counter deltas represent the interval ending at each sample. Never cross a missing interval.
export function average(values:{at:number;value:number|null}[],seconds:number){
 let start=0
 return values.map(({at,value},i)=>{
  if(value===null){start=i+1;return null}
  if(i&&at-values[i-1].at>3500)start=i
  let sum=0,weight=0
  for(let j=i;j>=start && values[j].at>at-seconds*1000;j--){
   const left=j===start?values[j].at-1000:values[j-1].at
   const dt=Math.max(0,values[j].at-Math.max(left,at-seconds*1000))
   sum+=values[j].value!*dt
   weight+=dt
  }
  return weight?sum/weight:value
 })
}

// Slope-limited cubic segments pass through the plotted values without overshooting peaks.
export function curve(points:XY[]){
 if(!points.length)return ''
 const slope=points.slice(1).map(({x,y},i)=>(y-points[i].y)/(x-points[i].x||1))
 const tangent=points.map((_,i)=>{
  const left=slope[i-1],right=slope[i]
  return left*right>0?2*left*right/(left+right):0
 })
 let path='M '+points[0].x+' '+points[0].y
 for(let i=1;i<points.length;i++){
  const a=points[i-1],b=points[i],h=(b.x-a.x)/3
  path+=' C '+[a.x+h,a.y+tangent[i-1]*h,b.x-h,b.y-tangent[i]*h,b.x,b.y].join(' ')
 }
 return path
}
