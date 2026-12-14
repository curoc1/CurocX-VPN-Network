import {chromium} from '@playwright/test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const browser=await chromium.launch({channel:'msedge',headless:true})
try{
 const p=await browser.newPage({reducedMotion:'reduce'})
 p.setDefaultTimeout(12000)
 await p.goto(new URL('/#hiz-kurallari',process.env.STUDIO_URL||'http://127.0.0.1:4390').href)
 const field=p.locator('.workPage input[type=file]')
 const rules=['Limit','Priority','Block','Quota'].map((kind,i)=>({kind,id:i+1,value:[1250,2,0,3200][i],profile:'Test',target:'example.exe',direction:'Both',allow:false,notify_at:80,active:true,installed:true,path:''}))
 await field.setInputFiles({name:'rules.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({rules}))})
 await p.getByText('4 kural').waitFor()
 const download=p.waitForEvent('download')
 await p.getByText('Pasif kuralları dışa aktar').click()
 const data=JSON.parse(await readFile(await (await download).path(),'utf8'))
 assert.deepEqual(data.rules.map(r=>r.kind),rules.map(r=>r.kind))
 assert(data.rules.every(r=>!r.active&&!r.installed))
 await field.setInputFiles({name:'bad.json',mimeType:'application/json',buffer:Buffer.from('{"rules":[{}]}')})
 await p.getByText('Dosya okunamadı.',{exact:false}).waitFor()
 await p.getByText('4 kural').waitFor()
 console.log('rules PASS')
}finally{await browser.close()}
