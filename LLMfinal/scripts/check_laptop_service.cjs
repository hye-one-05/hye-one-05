// New laptop journey. Synthetic webcam/TTS; real local HTTP and cached product facts.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8780';
const folder=path.join(root,'experiments/laptop_service');fs.mkdirSync(folder,{recursive:true});
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true}),p=await browser.newPage({viewport:{width:1280,height:720}}),checks=[],audits=[],errors=[];let uploads=0;
 p.on('pageerror',e=>errors.push(e.message));const before=(await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts;
 try{
  await p.addInitScript(()=>{
   window.__spoken=[];window.__deny=false;window.__stops=0;
   window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
   Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{getVoices:()=>[{name:'QA Korean',lang:'ko-KR',localService:true}],addEventListener(){},cancel(){},speak(u){window.__spoken.push(u.text);u.onstart?.();},resume(){}}});
   Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{
    if(window.__deny)throw new DOMException('Denied','NotAllowedError');
    const c=document.createElement('canvas');c.width=640;c.height=480;const x=c.getContext('2d');x.fillStyle='#ffcf00';x.fillRect(0,0,640,480);x.fillStyle='#262626';x.fillRect(100,100,400,260);x.fillStyle='white';x.font='30px sans-serif';x.fillText('EYES TEST',130,210);
    const s=c.captureStream(10);for(const t of s.getTracks()){const stop=t.stop.bind(t);t.stop=()=>{window.__stops++;stop();};}return s;
   }});
  });
  async function audit(name){await p.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const a=await p.evaluate(()=>axe.run());audits.push({name,violations:a.violations});assert.equal(a.violations.length,0,JSON.stringify(a.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}))));}
  async function fitsDialog(){const x=await p.locator('#profile-dialog').evaluate(e=>({scroll:e.scrollHeight,client:e.clientHeight,width:e.scrollWidth,box:e.clientWidth,top:e.getBoundingClientRect().top,bottom:e.getBoundingClientRect().bottom}));assert(x.scroll<=x.client+1&&x.width<=x.box+1&&x.top>=0&&x.bottom<=await p.evaluate(()=>innerHeight),JSON.stringify(x));}
  async function mainFits(w,h){await p.setViewportSize({width:w,height:h});assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight));for(const id of ['start-shopping','camera-button','file-button']){const x=await p.locator('#'+id).boundingBox();assert(x&&x.y>=0&&x.y+x.height<=h-(w<=600?70:0),`${id} clipped ${w}x${h}: ${JSON.stringify(x)}`);}}
  await p.goto(base+'/shop');await p.waitForFunction(()=>window.EyesAccount?.ready&&!document.getElementById('start-shopping').disabled);
  assert.equal(await p.locator('#allergen-options input:checked').count(),0);assert(await p.locator('#auto-voice').isChecked());checks.push('fresh guest has no invented allergy and voice output starts enabled');
  for(const [w,h] of [[1366,768],[1280,720],[800,600],[390,844],[320,667]])await mainFits(w,h);
  await p.setViewportSize({width:1280,height:720});await audit('laptop-start');await p.screenshot({path:path.join(folder,'start.png')});
  await p.locator('#start-shopping').click();await p.locator('#profile-dialog').waitFor();assert(await p.locator('#profile-page-allergens').isVisible());
  for(const [w,h] of [[1280,720],[800,600],[390,844],[320,667]]){await p.setViewportSize({width:w,height:h});for(const id of ['allergens','food','voice']){await p.locator('#profile-tab-'+id).click();await fitsDialog();}}
  await p.setViewportSize({width:1280,height:720});await p.locator('#profile-tab-allergens').click();await p.locator('#allergen-0').check();await p.locator('#allergen-1').check();await audit('laptop-allergy-profile');
  await p.locator('#profile-tab-food').click();await p.locator('#avoid').fill('카페인');await p.locator('#avoid').dispatchEvent('change');await p.locator('#sugar-enabled').check();await fitsDialog();await audit('laptop-food-profile');
  await p.locator('#profile-tab-voice').click();await p.locator('#profile-display-name').fill('노트북 시험');await audit('laptop-voice-profile');
  checks.push('profile has keyboard-accessible pages that fit four viewport sizes without scroll');
  const response=await p.request.post(base+'/api/analyze-sample',{data:{sample_id:'C001',profile:{allergens:['우유','땅콩'],avoid_ingredients:['카페인'],sugar_limit_g_per_100g:10},view:'partial'}});assert.equal(response.status(),200);const known=await response.json();assert(known.allergen_results.some(x=>x.allergen==='땅콩'&&x.decision==='CONTAINS'));
  await p.route('**/api/camera-check',r=>r.fulfill({json:{code:'text_ready',ready:true,message:'가상 시험에서 상품 글자가 읽힙니다.'}}));
  await p.route('**/api/analyze',r=>{uploads++;assert(r.request().postDataBuffer().toString('utf8').includes('카페인'));return r.fulfill({json:known});});
  await p.locator('#profile-register').click();await p.locator('#camera-dialog').waitFor();await p.waitForFunction(()=>document.getElementById('camera-auto').getAttribute('aria-pressed')==='true');await audit('laptop-guided-camera');
  await p.locator('#result').waitFor({timeout:20000});await p.waitForFunction(()=>!window.EyesApp.working);await p.waitForTimeout(1200);assert.equal(uploads,1);assert(await p.evaluate(()=>__stops>0));assert(await p.evaluate(()=>__spoken.some(t=>t.includes('땅콩')&&t.includes('함유'))));
  await audit('laptop-spoken-result');await p.screenshot({path:path.join(folder,'result.png')});checks.push('save opens auto camera; exactly one frame carries profile; product warning reaches Korean speech; stream released');
  await p.locator('#top-new-analysis').click();await p.reload();await p.waitForFunction(()=>window.EyesAccount?.ready);assert.equal(await p.locator('#allergen-options input:checked').count(),0);assert.deepEqual(await p.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('eyes-profile'))),[]);
  await p.evaluate(()=>window.__deny=true);await p.locator('#start-shopping').click();await p.locator('#profile-dialog').waitFor();await p.locator('#profile-register').click();await p.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('권한이 꺼져'));assert(await p.evaluate(()=>__spoken.some(t=>t.includes('권한이 꺼져'))));assert(await p.locator('#camera-capture').isDisabled());await p.locator('#camera-close').click();checks.push('guest profile clears on reload; permission denial has spoken recovery without submitting an image');
  await p.locator('#service-help').click();assert(await p.evaluate(()=>__spoken.some(t=>t.startsWith('EYES 사용 방법'))));checks.push('spoken instructions are available before camera or analysis');
  assert.deepEqual(errors,[]);assert.equal((await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
 }finally{
  await browser.close();fs.writeFileSync(path.join(folder,'browser.json'),JSON.stringify({checks,audits,page_errors:errors,uploads,new_model_calls:0,scope:'Synthetic camera and TTS events; real local HTTP and C001 catalog facts. No physical camera, real speaker listening, screen reader or Android validation.'},null,2));
 }
 console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
