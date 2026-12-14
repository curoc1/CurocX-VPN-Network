import {chromium} from '@playwright/test'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'msedge',headless:true})
try{
const page=await browser.newPage({viewport:{width:1366,height:850}})
await page.goto((process.env.STUDIO_URL||'http://127.0.0.1:4390'))
await page.locator('.network-pulse__plot path[stroke]').first().waitFor()
await page.locator('.identity').waitFor({state:'hidden'})
const ranges=page.locator('.network-pulse__ranges button')
for(const [i,n] of [5,5,15,45].entries()){
 await ranges.nth(i).click()
 assert.equal(await page.locator('.timeline .avgNote').innerText(),n+' sn ort.')
 const path=await page.locator('.network-pulse__plot path[stroke]').last().getAttribute('d')
 assert(path.includes(' C ')&&!path.includes('NaN'))
}
await ranges.nth(1).click()
await page.locator('.network-pulse__plot').hover()
await page.locator('.instantReadout').waitFor()
await page.locator('.timeline').screenshot({path:'chart.local.png'})
await page.setViewportSize({width:390,height:844})
await page.locator('.timeline').screenshot({path:'chart-mobile.local.png'})
console.log('range, cubic, instant tooltip pass')
}finally{await browser.close()}
