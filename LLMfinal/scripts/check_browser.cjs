// Browser regression: explicitly injected error/race fixtures, then real cache demo.
const fs=require('node:fs');const path=require('node:path');const assert=require('node:assert/strict');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const root=path.resolve(__dirname,'..'),base='http://127.0.0.1:8765';
const fixture=(speech='UI 점검')=>({analysis_id:'ui-fixture',product_name:'UI 점검용 모의응답',speech,priority:'unknown',allergen_results:[],evidence:[],needs_additional_image:false,images:[{image_id:'fixture',size:[100,100]}],latency_seconds:0,cache_hit:true});
const json=(route,value,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});const checks=[];
 async function scenario(name,fn){const context=await browser.newContext({viewport:{width:1280,height:900}});const page=await context.newPage();try{await fn(page);checks.push({name,passed:true});console.log('PASS',name);}finally{await context.close();}}
 try{
  await scenario('injected-503-error-remains-visible-after-busy',async page=>{
   await page.route('**/api/analyze-sample',r=>json(r,{detail:'모델 연결 점검용 오류'},503));
   await page.goto(base+'/shop');await page.locator('#sample-select option').first().waitFor({state:'attached'});await page.locator('#sample-button').click();
   await page.locator('#error').waitFor({state:'visible'});await page.waitForTimeout(150);
   assert(await page.locator('#error').isVisible());assert(await page.locator('#sample-button').isEnabled());
  });
  await scenario('injected-offline-message',async page=>{
   await page.route('**/api/analyze-sample',r=>r.abort('failed'));await page.goto(base+'/shop');await page.locator('#sample-select option').first().waitFor({state:'attached'});await page.locator('#sample-button').click();
   await page.locator('#error').waitFor({state:'visible'});assert((await page.locator('#error').innerText()).includes('서버에 연결하지 못했습니다'));
  });
  await scenario('latest-profile-wins-and-reset-ignores-late-result',async page=>{
   await page.route('**/api/analyze-sample',r=>json(r,fixture('초기')));
   await page.route('**/api/rephrase',async route=>{const body=route.request().postDataJSON();const label=body.profile.allergens[0];await new Promise(resolve=>setTimeout(resolve,label==='땅콩'?350:20));await json(route,fixture('프로필 '+label));});
   await page.goto(base+'/shop');await page.locator('#sample-select option').first().waitFor({state:'attached'});await page.locator('#sample-button').click();await page.locator('#result').waitFor({state:'visible'});
   await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'땅콩');await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'밀');await page.waitForTimeout(600);
   assert.equal(await page.locator('#speech-text').innerText(),'프로필 밀');
   await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'땅콩');await page.locator('#top-new-analysis').click();await page.waitForTimeout(500);assert(await page.locator('#result').isHidden());
  });
  await scenario('file-can-be-selected-again-and-bad-type-is-rejected',async page=>{
   await page.goto(base+'/shop');const source=path.join(root,'data/raw/official_pages/S001.png');
   await page.locator('#file-input').setInputFiles(source);await page.locator('#clear-file').click();
   await page.locator('#file-input').setInputFiles(source);assert(await page.locator('#selected-file').isVisible());
   await page.locator('#clear-file').click();await page.locator('#file-input').setInputFiles({name:'bad.txt',mimeType:'text/plain',buffer:Buffer.from('invalid')});
   assert(await page.locator('#error').isVisible());assert(await page.locator('#selected-file').isHidden());
  });
  await scenario('missing-demo-files-keep-upload-available',async page=>{
   await page.route('**/api/samples',r=>json(r,[]));await page.goto(base+'/shop');await page.waitForTimeout(150);
   assert(await page.locator('#sample-button').isDisabled());assert((await page.locator('#sample-note').innerText()).includes('직접 사진'));
   assert(await page.locator('#file-button').isEnabled());
  });
  await scenario('label-demo-starts-with-full-view',async page=>{
   let view;await page.route('**/api/analyze-sample',route=>{view=route.request().postDataJSON().view;return json(route,fixture());});
   await page.goto(base+'/shop');await page.locator('option[value="L001"]').waitFor({state:'attached'});await page.locator('#sample-select').selectOption('L001');await page.locator('#sample-button').click();await page.locator('#result').waitFor({state:'visible'});
   assert.equal(view,'full');assert(await page.locator('#sample-more').isHidden());
  });
  await scenario('real-cached-demo-and-explicit-restart',async page=>{
   const initial=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;
   await page.goto(base+'/shop');await page.locator('option[value="C001"]').waitFor({state:'attached'});
   await page.locator('#sample-select').selectOption('C001');await page.locator('#sample-button').click();await page.locator('#result').waitFor({state:'visible'});
   await page.locator('#additional-input').setInputFiles(path.join(root,'data/raw/official_pages/S001.png'));
   await page.locator('#restart-latest').waitFor({state:'visible'});assert((await page.locator('#speech-text').innerText()).includes('합치지'));
   await page.locator('#restart-latest').click();await page.waitForFunction(()=>document.getElementById('result-meta').textContent.includes('사진 1장'));
   assert((await page.locator('#speech-text').innerText()).includes('선택한 사진 한 장만'));
   assert((await page.locator('#speech-text').innerText()).includes('우유의 함유'));
   await page.locator('#result').evaluate(el=>el.scrollIntoView({block:'start'}));
   fs.mkdirSync(path.join(root,'output/screenshots'),{recursive:true});await page.screenshot({path:path.join(root,'output/screenshots/preandroid-recovery-desktop.png'),fullPage:true});
   await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
   await page.screenshot({path:path.join(root,'output/screenshots/preandroid-recovery-mobile.png'),fullPage:true});
   const final=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;assert.equal(final,initial);
  });
  await scenario('real-label-precaution-sugar-and-mobile-layout',async page=>{
   const errors=[];page.on('pageerror',error=>errors.push(error.message));
   const initial=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;
   await page.goto(base+'/shop');await page.locator('option[value="L002"]').waitFor({state:'attached'});
   await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'밀');await page.locator('#sample-select').selectOption('L002');
   await page.locator('#sample-button').click();await page.locator('#result').waitFor({state:'visible'});
   const text=await page.locator('#speech-text').innerText();assert(text.includes('혼입 가능성'));assert(text.includes('2.4그램'));assert(text.includes('기준량이 달라'));
   assert((await page.locator('#result-meta').innerText()).includes('이전 분석 재사용'));
   await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
   await page.screenshot({path:path.join(root,'output/screenshots/preandroid-label-mobile.png'),fullPage:true});
   assert.deepEqual(errors,[]);const final=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;assert.equal(final,initial);
  });
 }finally{await browser.close();fs.mkdirSync(path.join(root,'experiments/local_readiness'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/local_readiness/browser_checks.json'),JSON.stringify({scope:'injected UI failures/races plus actual cached development demo; no Android hardware',checks},null,2));}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
