import {chromium} from '@playwright/test'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'msedge',headless:true})
try{
const page=await browser.newPage({viewport:{width:1440,height:910}})
let regions=[]
page.on('request',r=>{if(r.url().includes('/api/live/aircraft?'))regions.push(r.url().split('?')[1])})
await page.goto((process.env.STUDIO_URL||'http://127.0.0.1:4390'))
await page.addStyleTag({content:'.appname{filter:blur(6px)}'})
await page.getByTitle('Dünya katmanları').click()
await page.waitForFunction(()=>/\d uçak/.test(document.querySelector('.coverage')?.textContent)&&/\d gemi/.test(document.querySelector('.coverage')?.textContent),null,{timeout:49000}).catch(()=>{})
console.log(await page.locator('.coverage').innerText())
await page.getByTitle('Kapat',{exact:true}).click()
await page.waitForTimeout(600)
await page.screenshot({path:'global.local.png'})
await page.mouse.move(700,300)
await page.mouse.down()
await page.mouse.move(480,320,{steps:10})
await page.mouse.up()
await page.waitForTimeout(2300)
console.log(regions)
assert(new Set(regions).size>1)
await page.getByText('VPN ve sunucu').click()
await page.waitForTimeout(600)
await page.screenshot({path:'setup.local.png'})
}finally{await browser.close()}
