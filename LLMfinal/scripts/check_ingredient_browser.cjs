// Actual cached development uploads: new source labels, speech and evidence UI.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base='http://127.0.0.1:8765';
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true}),checks=[];
 const cases=JSON.parse(fs.readFileSync(path.join(root,'experiments/ingredient_v5/development/protocol.json'),'utf8')).cases;
 try{for(const id of ['D01','D04']){
  const c=cases.find(x=>x.id===id),allergen=id==='D01'?'우유':'호두';
  const context=await browser.newContext({viewport:{width:390,height:844}}),page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(a=>localStorage.setItem('eyes-profile',JSON.stringify({allergens:[a],avoid_ingredients:[],sugar_limit_g_per_100g:null,auto_voice:false})),allergen);
  const before=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;
  await page.goto(base+'/shop');await page.locator('#allergen-17').waitFor({state:'attached'});
  await page.locator('#file-input').setInputFiles(path.join(root,c.path));
  const response=page.waitForResponse(r=>r.url().endsWith('/api/analyze')&&r.request().method()==='POST');
  await page.locator('#analyze-button').click();const result=await(await response).json();
  assert.equal(result.cache_hit,true);assert.equal(result.allergen_results[0].decision,'CONTAINS');
  assert.equal(result.allergen_results[0].source_kind,id==='D01'?'ingredient_table':'composition_statement');
  await page.locator('#result').waitFor({state:'visible'});
  assert.equal(await page.locator('#result-state').innerText(),'관련 원료 포함 확인');
  const speech=await page.locator('#speech-text').innerText();assert(speech.includes(allergen));
  assert(speech.includes(id==='D01'?'원재료명에 포함':'17.5퍼센트'));
  assert(!speech.includes('안전합니다'));
  await page.locator('.evidence-details summary').click();
  assert((await page.locator('#evidence-list').innerText()).includes(id==='D01'?'원재료명과 OCR 성분을 대조함':'원료 구성비와 OCR 수치를 대조함'));
  const evidence=result.evidence.find(x=>x.status==='OCR_SUPPORTED'&&x.source_kind);
  assert(evidence.lines.length>0);assert(evidence.context_heading);assert.equal(evidence.verifier_version,'ingredient-support-v5.1');
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
  await page.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const a11y=await page.evaluate(()=>axe.run());assert.equal(a11y.violations.length,0);
  assert.deepEqual(errors,[]);assert.equal((await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
  await page.screenshot({path:path.join(root,'output/screenshots/ingredient-v5-'+id+'-mobile.png'),fullPage:true});
  checks.push({id,source:c.source_type||c.type||'see protocol',passed:true,cache_hit:true,new_generation:0,automated_a11y_violations:0});
  await context.close();console.log('PASS',id);
 }}finally{await browser.close();fs.writeFileSync(path.join(root,'experiments/ingredient_v5/browser_checks.json'),JSON.stringify({scope:'actual cache-only development uploads; D04 explicitly synthetic, no Android hardware',checks},null,2));}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
