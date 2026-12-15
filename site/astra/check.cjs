const {chromium}=require('playwright')
const assert=require('node:assert/strict')
;(async()=>{const b=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--enable-unsafe-swiftshader']})
try{const p=await b.newPage({viewport:{width:1440,height:850}});
await p.goto('https://www.curocx.com/',{waitUntil:'domcontentloaded',timeout:55000})
const t=p.locator('.cx-products > button').first(), links=p.locator('.cx-products div a')
await t.waitFor({timeout:30000})
for (const width of [1440,768,610,520,480,390,360,320]){
 await p.setViewportSize({width,height:820})
 await p.waitForTimeout(300)
 if(width<=760 && !await t.isVisible()) await p.locator('.cx-menu').click()
 await t.click({timeout:4500})
 await links.first().waitFor({timeout:3000})
 const rect=await links.first().boundingBox()
 const end=await p.locator(".flight-head-tools").first().boundingBox();assert(end.x+end.width<=width,"tools overflow "+width);const gap=await p.evaluate(()=>{
   const brand=document.querySelector('.flight-brand').getBoundingClientRect()
   const link=document.querySelector('.portfolio-entry').getBoundingClientRect()
   return Math.max(link.left-brand.right,link.top-brand.bottom)
 })
 console.log(width,rect.x,rect.width,gap)

 assert(rect.x>=0&&rect.x+rect.width<=width&&gap>=0)
 await t.press('ArrowDown');assert.equal(await p.evaluate(()=>document.activeElement.pathname),'/curofs/')
 await p.keyboard.press('ArrowDown');assert.equal(await p.evaluate(()=>document.activeElement.pathname),'/CurocxNetwork/')
 await p.keyboard.press('Escape');assert(await links.first().isHidden())
 await t.click();await p.mouse.click(10,300);assert(await links.first().isHidden())
}
for(const path of ['/curofs/','/CurocxNetwork/','/portfoy/']){
 let r=await p.request.get('https://www.curocx.com'+path);console.log(path,r.status(),(await r.text()).match(/<title>(.*?)<\/title>/)?.[1]);assert.equal(r.status(),200)
}
}finally{await b.close()}})()
