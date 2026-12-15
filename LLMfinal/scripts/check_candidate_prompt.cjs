// UI-only fixtures: no photos reach OCR/VLM, no real food claims or user writes.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const rt='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies';
const {chromium}=require(rt+'/node/node_modules/playwright');
const base=process.env.EYES_TEST_URL||'http://127.0.0.1:8783',out=path.resolve(process.env.EYES_TEST_OUT||path.resolve(__dirname,'../experiments/candidate_prompt'));fs.mkdirSync(out,{recursive:true});
const checks=[],errors=[],audits=[];
const pending={analysis_id:'ui-only-pending',source_mode:'capture_request',priority:'unknown',product_name:null,images:[],evidence:[],allergen_results:[{allergen:'우유',decision:'UNKNOWN'}],front_candidates:[{id:'ui-only-cheese',name:'도도한 나쵸 치즈맛',quantity:'92g',manufacturer:'오리온'},{id:'ui-only-other',name:'다른 상품 (시험용)',quantity:'100g',manufacturer:'시험용'}],needs_additional_image:true,requested_region:'제품명·맛·용량',catalog_lookup:{status:'identity_incomplete'},speech:'상품을 구별하기 어렵습니다. 다시 촬영해 주세요.'};
const confirmed={...pending,analysis_id:'ui-only-selected',source_mode:'catalog',priority:'contains',product_name:'도도한 나쵸 치즈맛',net_quantity:'92g',front_candidates:[],allergen_results:[{allergen:'우유',decision:'CONTAINS'}],speech:'상품 DB 기준 시험 안내입니다. 우유 함유 표시가 있습니다. 현재 포장 표시를 확인해 주세요.',product_details:{scope:'catalog',ingredients:'원재료 전체 문구 · UI 시험용으로 실제 식품정보가 아닙니다.'}};
let next=pending,confirmCalls=0,modelCalls=0,browser;
(async()=>{
 const before=await(await fetch(base+'/api/health')).json();
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});const p=await browser.newPage({viewport:{width:1440,height:810}});p.on('pageerror',e=>errors.push(e.message));
  await p.addInitScript(()=>{sessionStorage.setItem('eyes-access-mode','voice');window.__tts=[];speechSynthesis.speak=u=>{window.__tts.push({text:u.text,rate:u.rate});u.onstart?.();};speechSynthesis.cancel=()=>{};});
  await p.route('**/api/**',async r=>{
   const u=new URL(r.request().url()),method=r.request().method();
   if(u.pathname==='/api/analyze'){await new Promise(t=>setTimeout(t,40));return r.fulfill({json:structuredClone(next)});}
   if(u.pathname==='/api/confirm-product'){confirmCalls++;assert.equal(r.request().postDataJSON().product_id,'ui-only-cheese');return r.fulfill({json:confirmed});}
   if(method==='POST')return r.fulfill({json:{ok:true}});
   return r.continue();
  });
  await p.goto(base+'/shop');await p.waitForFunction(()=>window.EyesAccount?.ready&&document.body.classList.contains('single-screen'));
  await p.evaluate(()=>{EyesApp.applyPreferences({allergens:['우유'],avoid_ingredients:[],auto_voice:true});window.__camera=[];EyesCamera.open=options=>window.__camera.push(options);});
  const photo={name:'ui-only.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')};
  async function analyze(){await p.locator('#file-input').setInputFiles(photo);await p.locator('#analyze-button').click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest);}
  async function fit(){assert(await p.evaluate(()=>document.documentElement.scrollHeight<=innerHeight&&document.documentElement.scrollWidth<=innerWidth));}
  async function audit(name){await p.addScriptTag({path:path.resolve(__dirname,'../.local/a11y-tools/axe.min.js')});const a=await p.evaluate(()=>axe.run());audits.push({name,violations:a.violations.map(v=>v.id)});assert.deepEqual(audits.at(-1).violations,[]);}
  await analyze();assert(await p.locator('#front-candidates-dialog').isVisible());assert(await p.locator('#front-candidates-list button').first().isEnabled());assert(await p.locator('#front-candidates-list button').first().evaluate(e=>e===document.activeElement));assert.equal(confirmCalls,0);assert.equal(await p.locator('#front-candidates-list button').count(),2);
  const spoken=await p.evaluate(()=>window.__tts.at(-1));assert(spoken.text.includes('도도한 나쵸 치즈맛')&&/92(?:g|\s*그램)/.test(spoken.text)&&spoken.text.includes('다른 상품'));assert(!spoken.text.includes('함유 표시가 있습니다'));assert(Math.abs(spoken.rate-1.15)<0.0001);checks.push('uncertain result opens enabled, focused candidates and reads their identities at the faster rate without confirming or giving food claims');
  await audit('automatic-candidates');await fit();await p.screenshot({path:path.join(out,'candidates-desktop.png')});
  await p.keyboard.press('Escape');assert(await p.locator('#front-candidates-dialog').isHidden());assert(await p.locator('#front-candidates-open').evaluate(e=>e===document.activeElement));await p.locator('#front-candidates-open').click();checks.push('Escape restores focus and the candidates can be reopened');
  await p.locator('#front-candidates-list button').first().click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest.source_mode==='catalog');assert.equal(confirmCalls,1);assert(await p.locator('#front-candidates-dialog').isHidden());assert((await p.locator('#warnings-summary').innerText()).includes(' 우유')||(await p.locator('#warnings-summary').innerText()).includes('우유'));assert(!(await p.locator('#speech-text').innerText()).includes('원재료 전체'));assert((await p.evaluate(()=>window.__tts.at(-1).text)).includes('우유 함유'));checks.push('explicit choice immediately displays and narrates personalised cautions; long ingredients stay out of the main summary');
  await fit();await audit('compact-result');await p.screenshot({path:path.join(out,'result-desktop.png')});
  await p.locator('.evidence-details summary').click();assert((await p.locator('#evidence-dialog').innerText()).includes('원재료 전체 문구'));await p.locator('#evidence-dialog-close').click();checks.push('full ingredient text remains available in details');
  for(const size of [{width:1366,height:768},{width:390,height:844},{width:320,height:667}]){await p.setViewportSize(size);await fit();const box=await p.locator('#speak').boundingBox();assert(box&&box.y>=0&&box.y+box.height<=size.height);}
  await audit('compact-mobile');await p.screenshot({path:path.join(out,'result-mobile.png')});checks.push('desktop and 390/320px layouts fit one viewport with visible audio controls');
  await p.setViewportSize({width:1440,height:810});await p.evaluate(()=>{EyesApp.reset();EyesAccess.select('screen');window.__tts=[];});next=pending;await analyze();assert(await p.locator('#front-candidates-dialog').isVisible());assert.equal(await p.evaluate(()=>window.__tts.length),0);await p.locator('#front-candidates-none').click();assert.deepEqual(await p.evaluate(()=>window.__camera.at(-1)),{additional:true});assert.equal(confirmCalls,1);checks.push('voice-off stays silent and no matching candidate leads directly to label capture without auto-confirmation');
  await p.evaluate(()=>EyesApp.reset());next={...pending,front_candidates:[]};await analyze();assert(await p.locator('#front-candidates-dialog').isHidden());assert(await p.locator('#additional-camera').isVisible());checks.push('no candidates keeps the label-capture path available');
  await p.evaluate(()=>{Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{throw new DOMException('UI test only','NotAllowedError');}});});
  for(const [status,summary,region] of [['recognition_failed','글자 인식이 어려워요','앞면'],['catalog_not_found','DB 일치 정보 없음','뒷면']]){
   await p.evaluate(()=>EyesApp.reset());next={...pending,front_candidates:[],identification_status:status,capture_summary:summary};await analyze();
   assert.equal(await p.locator('#speech-text').innerText(),summary);
   await p.locator('#additional-camera').click();await p.locator('#camera-dialog').waitFor();
   assert((await p.locator('#camera-description').innerText()).includes(region));await p.locator('#camera-close').click();
   checks.push(status+' has a distinct result summary and requests the correct camera side');
  }
  const after=await(await fetch(base+'/api/health')).json();assert.equal(after.budget.generation_attempts,before.budget.generation_attempts);assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:true,checks,audits,page_errors:errors,new_api_calls:0,scope:'Synthetic UI response and speech fixtures; no recognition, food safety, real camera, or actual listening performance claim.'},null,2));console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length,new_api_calls:0}));
 }finally{await browser?.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
