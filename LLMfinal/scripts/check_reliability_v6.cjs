// Actual recovered-response cache + row OCR through the public UI.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base='http://127.0.0.1:8765';
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true}),checks=[];
 const context=await browser.newContext({viewport:{width:390,height:844}}),page=await context.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>localStorage.setItem('eyes-profile',JSON.stringify({allergens:['우유','땅콩'],avoid_ingredients:[],sugar_limit_g_per_100g:null,auto_voice:false})));
 const before=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;
 try{
  await page.goto(base+'/shop');await page.locator('#allergen-17').waitFor({state:'attached'});
  await page.locator('#file-input').setInputFiles(path.join(root,'data/derived/label_eval_v3/L007_top40.png'));
  const next=page.waitForResponse(r=>r.url().endsWith('/api/analyze')&&r.request().method()==='POST');
  await page.locator('#analyze-button').click();const result=await(await next).json();assert.equal(result.cache_hit,true);
  for(const a of ['우유','땅콩'])assert.equal(result.allergen_results.find(x=>x.allergen===a).decision,'CONTAINS');
  const support=result.evidence.find(x=>x.value==='땅콩'&&x.status==='OCR_SUPPORTED'&&x.lines.some(r=>r.pass_id==='ingredient-row-recognition-v3'));
  assert(support);assert(support.quote.includes('볶음땅콩분태'));assert(support.lines[0].confidence>=.85);
  await page.locator('#result').waitFor({state:'visible'});assert((await page.locator('#speech-text').innerText()).includes('볶음땅콩분태'));
  assert.equal(await page.locator('#result-state').innerText(),'관련 원료 포함 확인');checks.push('actual cached recovered input has supported milk and peanut');
  await page.locator('.evidence-details summary').click();
  await page.locator('.evidence-item').filter({hasText:'원재료명과 OCR 성분을 대조함'}).filter({hasText:'볶음땅콩분태'}).first().getByRole('button',{name:'사진에서 위치 보기'}).click();
  await page.locator('#evidence-canvas').waitFor({state:'visible'});assert(await page.locator('#evidence-canvas').evaluate(c=>c.width>0));checks.push('row evidence original pixel coordinates render');
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
  await page.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const audit=await page.evaluate(()=>axe.run());assert.equal(audit.violations.length,0);checks.push('new result has no automatic accessibility violation or mobile overflow');
  await page.screenshot({path:path.join(root,'output/screenshots/reliability-v6-peanut-mobile.png'),fullPage:true});
  await page.locator('#evidence-dialog-close').click();await page.locator('#nav-profile').click();
  await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'땅콩');await page.waitForFunction(()=>document.getElementById('speech-text').textContent.includes('땅콩')&&!document.getElementById('speech-text').textContent.includes('우유'));
  assert((await page.locator('#speech-text').innerText()).includes('볶음땅콩분태'));checks.push('profile rephrase keeps row support without VLM');
  await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'밀');await page.waitForFunction(()=>document.getElementById('speech-text').textContent.includes('밀 관련 전체 표시사항'));
  await page.locator('#profile-dialog-close').click();const add=page.waitForResponse(r=>r.url().endsWith('/api/analyze')&&r.request().method()==='POST');
  await page.locator('#additional-input').setInputFiles(path.join(root,'data/raw/official_labels/L007_ec0312cafd1b.jpg'));
  const merged=await(await add).json();assert.equal(merged.cache_hit,true);assert.equal(merged.merge_blocked,false);assert.equal(merged.allergen_results[0].decision,'CONTAINS');checks.push('same-product full-label follow-up still works');
  assert.deepEqual(errors,[]);assert.equal((await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
 }finally{
  await browser.close();fs.writeFileSync(path.join(root,'experiments/reliability_v6/browser_checks.json'),JSON.stringify({scope:'actual real-response cache and row OCR; prior API recovery is separate; no Android hardware',checks,page_errors:errors,new_generation_calls:0},null,2));
 }
 console.log(JSON.stringify({checks:checks.length,passed:true}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
