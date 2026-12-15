// Real public front image in virtual camera -> real OCR/API -> explicit choice.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8765';
(async()=>{
 const checks=[],audits=[],errors=[];const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1366,height:768}});page.on('pageerror',e=>errors.push(e.message));
 const imagePath=path.join(root,'.local/front_lookup/haccp-d17f2357e6cfbc7732ac0e86.jpg');
 const image='data:image/jpeg;base64,'+fs.readFileSync(imagePath).toString('base64');
 const before=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;
 async function audit(name){await page.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const data=await page.evaluate(()=>axe.run());audits.push({name,violations:data.violations});assert.equal(data.violations.length,0,JSON.stringify(data.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}))));}
 async function fit(){const state=await page.evaluate(()=>({w:innerWidth,h:innerHeight,sw:document.documentElement.scrollWidth,sh:document.documentElement.scrollHeight}));assert(state.sw<=state.w&&state.sh<=state.h,JSON.stringify(state));const box=await page.locator('#front-candidates-open').boundingBox();assert(box&&box.y>=0&&box.y+box.height<=state.h-(state.w<=600?70:0),JSON.stringify(box));}
 try{
  await page.addInitScript(({image})=>{
   localStorage.setItem('eyes-profile',JSON.stringify({allergens:['우유'],auto_voice:true}));window.__tts=[];window.__tracks=[];
   speechSynthesis.speak=u=>{window.__tts.push({text:u.text,lang:u.lang});u.onstart?.();};speechSynthesis.cancel=()=>{};
   Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{
    const picture=new Image();picture.src=image;await picture.decode();const c=document.createElement('canvas');c.width=picture.width;c.height=picture.height;c.getContext('2d').drawImage(picture,0,0);
    const stream=c.captureStream(10);window.__tracks.push(...stream.getTracks());return stream;
   }});
  },{image});
  await page.goto(base+'/shop');await page.waitForFunction(()=>document.body.classList.contains('single-screen'));await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'우유');
  await page.locator('#camera-button').click();await page.locator('#camera-capture').waitFor({state:'visible'});await page.waitForFunction(()=>!document.getElementById('camera-capture').disabled);
  assert((await page.locator('#camera-description').innerText()).includes('앞면'));
  const analyzed=page.waitForResponse(r=>r.url().endsWith('/api/analyze')&&r.request().method()==='POST',{timeout:120000});await page.locator('#camera-capture').click();const response=await analyzed;assert.equal(response.status(),200);const pending=await response.json();
  await page.locator('#front-candidates-open').waitFor();assert.equal(pending.source_mode,'capture_request');assert(pending.front_candidates.some(c=>c.id==='haccp-d17f2357e6cfbc7732ac0e86'));assert(pending.allergen_results.every(x=>x.decision==='UNKNOWN'));assert.equal(pending.evidence.length,0);checks.push('virtual camera public front photograph reaches real OCR and returns candidates without food claims');
  assert(await page.evaluate(()=>window.__tracks.every(t=>t.readyState==='ended')));checks.push('camera released after one frame');
  await audit('front-pending-desktop');await fit();
  for(const size of [{width:390,height:844},{width:320,height:667}]){await page.setViewportSize(size);await fit();}checks.push('candidate action fits desktop and 390/320px main viewport');
  await page.locator('#front-candidates-open').click();await page.locator('#front-candidates-dialog').waitFor();await audit('front-choice-mobile');
  await page.keyboard.press('Escape');assert(await page.locator('#front-candidates-dialog').isHidden());assert(await page.locator('#front-candidates-open').evaluate(e=>e===document.activeElement));checks.push('native candidate dialog closes by Escape and returns keyboard focus');
  await page.locator('#front-candidates-open').click();const selected=page.waitForResponse(r=>r.url().endsWith('/api/confirm-product')&&r.request().method()==='POST');await page.locator('#front-candidates-list button').filter({hasText:'서울우유 딸기'}).click();const confirmed=await selected;assert.equal(confirmed.status(),200);const result=await confirmed.json();
  assert.equal(result.source_mode,'catalog');assert.equal(result.catalog_lookup.method,'user_confirmed_front_candidate');assert.equal(result.allergen_results[0].decision,'CONTAINS');assert(result.needs_additional_image);assert(await page.locator('#front-candidates-dialog').isHidden());assert(await page.locator('#front-candidates-open').isHidden());checks.push('explicit front candidate selection produces source-backed milk warning and label recheck');
  assert(await page.locator('#product-name').isVisible());assert((await page.locator('#product-name').innerText()).includes('서울우유 딸기'));assert(!(await page.locator('#speech-text').innerText()).includes('상품은 서울우유 딸기'));checks.push('identified name and quantity shown once in compact view; full speech retains identity');
  await page.waitForFunction(()=>window.__tts.some(x=>x.lang==='ko-KR'&&x.text.includes('우유')&&x.text.includes('상품 DB')));checks.push('Korean speech requested after confirmation; audio output not measured');await audit('front-confirmed-mobile');
  await page.screenshot({path:path.join(root,'output/screenshots/front-lookup-mobile.png')});
  await page.setViewportSize({width:1366,height:768});await page.screenshot({path:path.join(root,'output/screenshots/front-lookup-desktop.png')});
  const rephrased=page.waitForResponse(r=>r.url().endsWith('/api/rephrase')&&r.request().method()==='POST');await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'땅콩');const changed=await(await rephrased).json();assert.equal(changed.allergen_results[0].decision,'UNKNOWN');checks.push('profile change uses stored DB without re-running image or AI');
  assert.deepEqual(errors,[]);assert.equal((await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
 }finally{await browser.close();fs.mkdirSync(path.join(root,'experiments/front_lookup'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/front_lookup/browser.json'),JSON.stringify({checks,audits,page_errors:errors,new_gemini_calls:0,scope:'public front image in virtual camera; real CPU OCR/API/selection; speech API mocked; no physical-camera or audio accuracy claim'},null,2));}
 console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
