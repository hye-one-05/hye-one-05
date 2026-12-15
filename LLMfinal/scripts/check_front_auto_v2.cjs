// Real public photograph and actual CPU OCR/API; no candidate confirmation click.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8765';
(async()=>{
 const checks=[],audits=[],errors=[];const browser=await chromium.launch({channel:'chrome',headless:true});const p=await browser.newPage({viewport:{width:1366,height:768}});p.on('pageerror',e=>errors.push(e.message));
 const before=(await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts;
 try{
  await p.addInitScript(()=>{localStorage.setItem('eyes-profile',JSON.stringify({allergens:['우유','땅콩'],auto_voice:true}));window.__tts=[];speechSynthesis.speak=u=>{window.__tts.push({text:u.text,lang:u.lang});u.onstart?.();};speechSynthesis.cancel=()=>{};});
  await p.goto(base+'/shop');await p.waitForFunction(()=>document.body.classList.contains('single-screen'));
  await p.locator('#file-input').setInputFiles(path.join(root,'.local/front_lookup/haccp-f5f864e41639800bcceb9394.jpg'));
  const waiting=p.waitForResponse(r=>r.url().endsWith('/api/analyze')&&r.request().method()==='POST',{timeout:180000});await p.locator('#analyze-button').click();const response=await waiting;assert.equal(response.status(),200);const result=await response.json();
  assert.equal(result.source_mode,'catalog');assert.equal(result.catalog_lookup.method,'front_ocr_components_quantity');assert.equal(result.product_name,'덴마크 드링킹 요구르트 복숭아');assert.equal(result.net_quantity,'310ml');assert(await p.locator('#front-candidates-open').isHidden());checks.push('real front image automatically links exact DB product and 310ml without user selection');
  assert.deepEqual(Object.fromEntries(result.allergen_results.map(r=>[r.allergen,r.decision])),{'우유':'CONTAINS','땅콩':'UNKNOWN'});assert(result.needs_additional_image);assert(result.evidence.every(e=>e.status==='CATALOG_SUPPORTED'&&!e.lines.length));checks.push('automatic identity uses catalog allergen evidence and preserves current-label recheck');
  const proof=result.catalog_lookup.identity_evidence;assert(proof.name_components.some(x=>x.quote.toLowerCase().includes('peach')));assert(proof.ocr_lines.some(x=>x.pass_id==='front_latin_quantity'&&x.text==='310ml'));checks.push('literal bilingual name and English quantity evidence retained without invented units');
  for(const viewport of [{width:1366,height:768},{width:390,height:844},{width:320,height:667}]){await p.setViewportSize(viewport);assert(await p.locator('#product-name').isVisible());assert(await p.evaluate(()=>document.documentElement.scrollHeight<=innerHeight&&document.documentElement.scrollWidth<=innerWidth));}checks.push('long recognized name and main actions fit desktop and mobile viewport');
  await p.waitForFunction(()=>window.__tts.some(x=>x.lang==='ko-KR'&&x.text.includes('우유')));checks.push('automatic match requests Korean speech; actual audio not measured');
  for(const name of ['automatic-result','automatic-evidence']){
   if(name==='automatic-evidence')await p.locator('.evidence-details summary').click();
   await p.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const audit=await p.evaluate(()=>axe.run());audits.push({name,violations:audit.violations});assert.equal(audit.violations.length,0,JSON.stringify(audit.violations.map(v=>v.id)));
  }
  await p.locator('#evidence-dialog-close').click();await p.screenshot({path:path.join(root,'output/screenshots/front-auto-v2-mobile.png')});
  await p.locator('#top-new-analysis').click();await p.locator('#sample-select').selectOption('F001');const demoWait=p.waitForResponse(r=>r.url().endsWith('/api/analyze-sample')&&r.request().method()==='POST');await p.locator('#sample-button').click();const demo=await(await demoWait).json();assert.equal(demo.source_mode,'catalog');assert.equal(demo.sample_source.type,'haccp_front_image');assert.equal(demo.catalog_lookup.method,'front_ocr_components_quantity');checks.push('front automatic demo F001 follows the same image-only recognition path with source attribution');
  assert.deepEqual(errors,[]);assert.equal((await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
 }finally{await browser.close();fs.mkdirSync(path.join(root,'experiments/front_auto_v2'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/front_auto_v2/browser.json'),JSON.stringify({checks,audits,page_errors:errors,new_gemini_calls:0,scope:'public source photo with real local OCR and API; speech request mocked; not physical camera accuracy'},null,2));}
 console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
