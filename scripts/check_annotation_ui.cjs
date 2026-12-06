// Local-only functional smoke test. Set NODE_PATH to the bundled node_modules.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
fs.mkdirSync(path.resolve('tmp'),{recursive:true});
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1100,height:900},acceptDownloads:true});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const url=pathToFileURL(path.resolve('data/annotation_brightness_softness_thinness_v1/listener/index.html')).href;
 await page.goto(url);
 await page.locator('#rater').fill('QA001');await page.locator('#experience').selectOption('amateur');
 await page.locator('#start').click();
 await page.waitForFunction(()=>document.getElementById('audio').readyState>=1);
 assert.equal(await page.locator('#scales input:checked').count(),0);
 assert.equal(await page.locator('#next').isDisabled(),true);
 // Verify repeat separation for many participant-specific orders and all blocks.
 const schedules=await page.evaluate(()=>{
  const checks=[];
  for(let p=0;p<60;p++)for(const b of ['pilot','A','B','C','D']){
   const s=schedule('P'+p,b);const first={};
   for(let i=0;i<s.length;i++){if(s[i].repeat)checks.push(i-first[s[i].id]);else first[s[i].id]=i;}
  }return checks;
 });assert.ok(Math.min(...schedules)>=9);
 // Seeking to the end must not mark an unheard recording as listened.
 await page.locator('#audio').evaluate(a=>{a.currentTime=Math.max(0,a.duration-.02);});
 await page.waitForTimeout(300);
 assert.equal(await page.locator('#next').isDisabled(),true);
 await page.locator('#audio').evaluate(a=>{a.currentTime=0;});
 await page.waitForTimeout(200);
 await page.locator('#audio').evaluate(a=>a.play());
 await page.waitForFunction(()=>!document.getElementById('next').disabled,null,{timeout:12000});
 for(const k of ['brightness','softness','thinness'])await page.locator(`input[name="${k}"][value="5"]`).check();
 await page.locator('#next').click();
 assert.match(await page.locator('#progress').textContent(),/第 2/);
 await page.reload();await page.locator('#rater').fill('QA001');await page.locator('#experience').selectOption('amateur');await page.locator('#start').click();
 assert.match(await page.locator('#progress').textContent(),/第 2/);
 // Export CSV and JSON; restore JSON in a clean browser context.
 await page.locator('#comment').fill('=SUM(1,2)');
 const [csv]=await Promise.all([page.waitForEvent('download'),page.locator('#csv').click()]);
 await csv.saveAs('tmp/annotation_ui_ratings.csv');
 const text=fs.readFileSync('tmp/annotation_ui_ratings.csv','utf8');assert.ok(text.includes("'=SUM(1,2)"));
 const [backup]=await Promise.all([page.waitForEvent('download'),page.locator('#json').click()]);
 await backup.saveAs('tmp/annotation_ui_backup.json');
 const context=await browser.newContext();const fresh=await context.newPage();await fresh.goto(url);
 await fresh.locator('#import').setInputFiles(path.resolve('tmp/annotation_ui_backup.json'));
 await fresh.waitForFunction(()=>!document.getElementById('task').hidden);
 assert.match(await fresh.locator('#progress').textContent(),/第 2/);
 await page.screenshot({path:'tmp/annotation_ui_desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
 await page.screenshot({path:'tmp/annotation_ui_mobile.png',fullPage:true});
 const review=await browser.newPage();await review.goto(pathToFileURL(path.resolve('data/annotation_brightness_softness_thinness_v1/researcher/review.html')).href);
 await review.locator('#verdict').selectOption('accept');await review.locator('#next').click();await review.locator('#prev').click();assert.equal(await review.locator('#verdict').inputValue(),'accept');
 assert.deepEqual(errors,[]);
 fs.writeFileSync('data/annotation_brightness_softness_thinness_v1/researcher/ui_validation.json',JSON.stringify({passed:true,browser:'Microsoft Edge headless',repeat_min_distance:Math.min(...schedules),participant_schedules_checked:300,checks:['blank scores','actual playback gate','seek bypass blocked','score save','resume','CSV formula escape','JSON restore','mobile width','review persistence'],note:'Functional tests do not constitute human listening review'},null,2));
 console.log('PASS: offline UI, playback gate, 300 schedules, resume, exports, restore, mobile, review');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
