import {chromium} from '@playwright/test'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'msedge',headless:true})
try{
 const page=await browser.newPage({viewport:{width:1366,height:850}})
 await page.goto((process.env.STUDIO_URL||'http://127.0.0.1:4390'))
 await page.addStyleTag({content:'.appname{filter:blur(7px)}'})
 await page.locator('.worldStatus').waitFor()
 await page.waitForFunction(()=>document.querySelector('.worldStatus')?.innerText.match(/Uçak · (Dünya|Son kayıt).*\d+/)&&document.querySelector('.worldStatus')?.innerText.match(/Gemi · (Dünya|Kısmi).*\d+/),null,{timeout:55000})
 await page.locator('.netlink').click()
 const usa=page.locator('aside .proc').filter({hasText:'Amerika Birleşik Devletleri'})
 if(await usa.count()){
  await usa.click()
  await page.getByLabel('Ülke kutusunu kapat').click()
 }else{
  await page.getByTitle('Kapat',{exact:true}).click()
  await page.mouse.move(680,330)
  await page.mouse.down()
  await page.mouse.move(880,335,{steps:10})
  await page.mouse.up()
 }
 await page.waitForTimeout(3300)
 await page.screenshot({path:'abroad.local.png'})
 console.log(await page.locator('.worldStatus').innerText(),await page.locator('.row').innerText())
 const invalid=await page.request.get(new URL('/api/country/INVALID',page.url()).href)
 assert.equal(invalid.status(),404)
}finally{await browser.close()}
