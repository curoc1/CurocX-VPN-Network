import {chromium} from '@playwright/test'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'msedge',headless:true})
try{
 const page=await browser.newPage({reducedMotion:'reduce',viewport:{width:1250,height:800}})
 await page.addInitScript(()=>{
  const gl=WebGL2RenderingContext.prototype, last=new WeakMap()
  window.changes={}
  for(const name of ['bufferData','bufferSubData']){
   const fn=gl[name]
   gl[name]=function(...args){
    const data=args[name==='bufferData'?1:2]
    if(args[0]===this.ARRAY_BUFFER&&data instanceof Float32Array&&data.length>=30&&data.length%3===0){
     const key=this.getParameter(this.ARRAY_BUFFER_BINDING)
     const len=Math.hypot(data[0],data[1],data[2])
     if(len>1.99&&len<2.025&&key){
      const before=last.get(key)
      if(before&&before.length===data.length){
       let moving=0
       for(let i=0;i<data.length;i+=3){
        const d=Math.hypot(data[i]-before[i],data[i+1]-before[i+1],data[i+2]-before[i+2])*3185500
        if(d>0.02&&d<2000)moving++
       }
       window.changes[data.length/3]=Math.max(window.changes[data.length/3]||0,moving)
      }
      last.set(key,data.slice())
     }
    }
    return fn.apply(this,args)
   }
  }
 })
 // Known test area with real regional data. Exclude global tiles to isolate each buffer.
 await page.route('**/api/origin',r=>r.fulfill({json:{lat:41,lon:29,label:'Test',source:'fixture'}}))
 await page.route('**/api/live/world-aircraft',r=>r.abort())
 await page.route('**/api/tiles/**',r=>r.abort())
 await page.goto((process.env.STUDIO_URL||'http://127.0.0.1:4390/'))
 await page.locator('.row button').first().click()
 await page.getByTitle('Başlangıç noktasına git').click()
 await page.waitForFunction(()=>[...document.querySelectorAll('.row strong')].slice(1).every(n=>Number(n.textContent.replaceAll('.',''))>10),null,{timeout:35000})
 const result=await page.waitForFunction(()=>{
  const [air,sea]=[...document.querySelectorAll('.row strong')].slice(1).map(n=>Number(n.textContent.replaceAll('.','')))
  return window.changes[air]&&window.changes[sea]?{air,sea,airMoved:window.changes[air],seaMoved:window.changes[sea]}:null
 },null,{timeout:40000})
 const counts=await result.jsonValue()
 console.log(counts)
 assert(counts.airMoved>0&&counts.seaMoved>0)
}finally{await browser.close()}
