import {describe,it,expect} from 'vitest'
import {curve,average,averageSeconds} from './series'
describe('traffic series',()=>{
 it('uses seconds and preserves raw samples',()=>{
  const values=[0,0,0,0,100,0,0].map((value,i)=>({at:i*1000,value}))
  expect(average(values,5)).toEqual([0,0,0,0,20,20,20])
  expect(values[4].value).toBe(100)
  expect([30,60,300,900].map(averageSeconds)).toEqual([5,5,15,45])
 })
 it('restarts on missing samples and long gaps',()=>{
  expect(average([{value:5,at:0},{value:null,at:1000},{value:10,at:2000},{value:1,at:10000}],5)).toEqual([5,null,10,1])
 })
 it('keeps cubic control points between actual endpoints',()=>{
  const rows=[3,7,80,2,2,1,1,5,100].map((y,i)=>({x:i*i,y}))
  const parts=curve(rows).split(' C ').slice(1)
  expect(parts.length).toBe(rows.length-1)
  parts.forEach((s,i)=>{
   const [x,y,a,b]=s.split(' ').map(Number)
   expect(x).toBeLessThan(a)
   for(const v of [y,b]){
    expect(v).toBeGreaterThanOrEqual(Math.min(rows[i].y,rows[i+1].y))
    expect(v).toBeLessThanOrEqual(Math.max(rows[i].y,rows[i+1].y))
   }
  })
 })
})
