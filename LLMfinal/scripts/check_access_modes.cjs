// Isolated browser fixtures. No real login, microphone, camera, OCR or VLM calls.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright')),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8783';
const out=path.resolve(process.env.EYES_TEST_OUT||path.resolve(__dirname,'../experiments/access_modes'));fs.mkdirSync(out,{recursive:true});
const checks=[],audits=[],errors=[];
const pending={analysis_id:'ui-mode-pending',source_mode:'capture_request',priority:'unknown',product_name:null,images:[],evidence:[],allergen_results:[{allergen:'우유',decision:'UNKNOWN'}],front_candidates:[{id:'ui-only-product',name:'도도한 나쵸 치즈맛',quantity:'92g',manufacturer:'오리온'}],needs_additional_image:true,catalog_lookup:{status:'identity_incomplete'},speech:'상품 후보를 확인해 주세요.'};
const confirmed={...pending,analysis_id:'ui-mode-result',front_candidates:[],source_mode:'catalog',priority:'contains',product_name:'도도한 나쵸 치즈맛',net_quantity:'92g',allergen_results:[{allergen:'우유',decision:'CONTAINS'}],speech:'시험용 상품 DB 안내입니다. 우유 함유 표시가 있습니다. 현재 포장 표시를 확인해 주세요.'};
let browser;
(async()=>{
 const before=await(await fetch(base+'/api/health')).json();
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});
  for(const mode of ['voice','screen']){
   const context=await browser.newContext({viewport:{width:1440,height:810}}),p=await context.newPage(),spoken=[];let user=null,confirmCount=0;
   await p.exposeFunction('recordModeSpeech',text=>spoken.push(text));
   await p.addInitScript(()=>{
    window.__tts=[];window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};speechSynthesis.getVoices=()=>[{name:'UI test Korean',lang:'ko-KR',localService:true}];speechSynthesis.speak=u=>{window.__tts.push(u.text);window.recordModeSpeech(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),1);};speechSynthesis.cancel=()=>{};
    Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{throw new DOMException('UI test only','NotAllowedError');}});
   });
   p.on('pageerror',e=>errors.push(e.message));
   await p.route('**/api/**',r=>{
    const url=new URL(r.request().url()),method=r.request().method();
    if(url.pathname==='/api/account/me')return r.fulfill({json:{user}});
    if(url.pathname==='/api/account/login'){user={id:'ui-only-user',username:'ui-only',display_name:'시험용',preferences:{allergens:[],avoid_ingredients:[],auto_voice:mode==='screen',profile_configured:false}};return r.fulfill({json:{user}});}
    if(url.pathname==='/api/account/logout'){user=null;return r.fulfill({json:{ok:true}});}
    if(url.pathname==='/api/account/profile'){const data=r.request().postDataJSON();user={...user,...data,preferences:{...data.preferences,profile_configured:true}};return r.fulfill({json:{user}});}
    if(url.pathname==='/api/analyze')return r.fulfill({json:pending});
    if(url.pathname==='/api/confirm-product'){confirmCount++;return r.fulfill({json:confirmed});}
    if(method!=='GET')return r.fulfill({json:{ok:true}});
    return r.continue();
   });
   async function audit(name){await p.addScriptTag({path:path.resolve(__dirname,'../.local/a11y-tools/axe.min.js')});const a=await p.evaluate(()=>axe.run());audits.push({name,violations:a.violations.map(x=>x.id)});assert.deepEqual(audits.at(-1).violations,[]);}
   async function fit(){assert(await p.evaluate(()=>document.documentElement.scrollHeight<=innerHeight&&document.documentElement.scrollWidth<=innerWidth));}
   await p.goto(base);assert(await p.locator('#entry-mode').isVisible());assert.equal(await p.locator('#entry-help').count(),0);assert(!(await p.locator('body').innerText()).includes('시각장애'));await fit();
   if(mode==='voice'){await audit('entry-choice');await p.screenshot({path:path.join(out,'mode-choice-desktop.png')});await p.setViewportSize({width:320,height:667});await fit();await p.screenshot({path:path.join(out,'mode-choice-mobile.png')});await p.setViewportSize({width:1440,height:810});}
   await p.locator('#entry-mode-'+mode).click();await p.locator('#entry-login').click();await p.locator('#entry-auth').waitFor();await p.waitForTimeout(120);
   if(mode==='voice'){assert(spoken.some(s=>s.includes('로그인 없이 이용')&&s.includes('화면')),JSON.stringify(spoken));assert(spoken.some(s=>s.includes('아이디')&&s.includes('입력칸')&&s.includes('비밀번호')));await p.keyboard.press('Tab');await p.waitForTimeout(50);assert(spoken.at(-1).includes('비밀번호'));checks.push('voice choice narrates entry, login and keyboard-focus positions without reading credentials');}
   else assert.equal(spoken.length,0);
   await p.locator('#entry-username').fill('ui_only');await p.locator('#entry-password').fill('UI-only-test-value');await p.locator('#entry-submit').click();await p.waitForURL('**/shop*');await p.locator('#profile-dialog').waitFor();await p.waitForTimeout(250);
   assert.equal(await p.evaluate(()=>EyesAccess.mode),mode);assert.equal(await p.locator('#auto-voice').isChecked(),mode==='voice');
   if(mode==='voice')assert(spoken.some(s=>s.includes('프로필 설정 화면')&&s.includes('저장하고 촬영 시작')&&s.includes('화면')));else assert.equal(spoken.length,0);
   await p.locator('#allergen-options label').filter({hasText:/^우유$/}).click();await p.locator('#profile-tab-food').click();
   await p.locator('#avoid').fill('우유, 카페인');await p.locator('#avoid').dispatchEvent('change');await p.locator('#sugar-enabled').check();await p.locator('#sugar-limit').fill('10');await p.locator('#sugar-limit').dispatchEvent('change');
   for(const summary of [await p.locator('#profile-summary').innerText(),await p.locator('#side-conditions').innerText()]){assert.equal((summary.match(/우유/g)||[]).length,1);assert(summary.includes('카페인')&&summary.includes('10g/100g'));}
   await p.locator('#profile-tab-voice').click();assert(!(await p.locator('#profile-auto-voice').locator('..').isVisible()));await p.locator('#profile-tab-allergens').click();await p.locator('#profile-register').click();await p.locator('#camera-dialog').waitFor();await p.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('카메라 권한이 꺼져'));await p.waitForTimeout(200);
   checks.push(mode+' profile summarizes unique allergens, avoided ingredients and the sugar threshold without another voice-mode setting');
   if(mode==='voice'){assert(spoken.some(s=>s.includes('우유 선택했습니다')));assert(spoken.some(s=>s.includes('카메라 권한이 꺼져')&&s.includes('사진 선택')&&s.includes('화면')));checks.push('voice mode survives login preferences and guides profile selection and camera errors with available button positions');}else{assert.equal(spoken.length,0);checks.push('screen mode survives saved auto-voice=true and stays silent through login, profile and camera errors');}
   if(mode==='screen'){await p.locator('#camera-repeat-guide').click();assert(spoken.at(-1).includes('상품'));checks.push('screen mode reads camera guidance only on an explicit listening button');}
   await p.locator('#camera-close').click();const beforeResult=spoken.length;
   const photo={name:'ui-only.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')};
   await p.locator('#file-input').setInputFiles(photo);await p.locator('#analyze-button').click();await p.locator('#front-candidates-dialog').waitFor();assert.equal(confirmCount,0);
   const candidateSpeech=await p.evaluate(()=>EyesAssisted.resultSpeech({...EyesApp.latest,speech:'미확정 상품의 성분을 안내하면 안 됩니다.'}));assert(candidateSpeech.includes('선택')&&!candidateSpeech.includes('미확정 상품의 성분'));
   if(mode==='voice')assert(/92(?:g|\s*그램)/.test(spoken.at(-1))&&spoken.at(-1).includes('화면'));else assert.equal(spoken.length,beforeResult);
   await p.locator('#front-candidates-list button').click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest.source_mode==='catalog');
   assert(!(await p.locator('#auto-voice').locator('..').isVisible()));
   const narration=await p.evaluate(()=>{
    const result=EyesApp.latest,access=EyesAccess,base=EyesAssisted.resultSpeech(result),controls=access.resultControls();
    let fallback;try{window.EyesAccess=undefined;fallback=EyesAssisted.resultSpeech(result);}finally{window.EyesAccess=access;}
    return {speech:result.speech,base,controls,fallback};
   });
   assert.equal(narration.base,narration.speech);assert(narration.controls.includes('카메라로 추가 확인'));assert.equal((narration.fallback.match(/카메라로 추가 확인/g)||[]).length,1);
   checks.push(mode+' result keeps next-action guidance in result controls and preserves the legacy fallback and explicit candidate selection');
   if(mode==='voice'){assert(spoken.at(-1).includes('우유 함유')&&spoken.at(-1).includes('안내 듣기')&&spoken.at(-1).includes('화면'));checks.push('voice mode automatically narrates candidate identity and positions, then confirmed cautions and result controls');}
   else{assert.equal(spoken.length,beforeResult);await p.locator('#speak').click();assert(spoken.at(-1).includes('우유 함유'));checks.push('screen mode stays silent for candidates and results until the listening button is pressed');}
   await fit();await audit(mode+'-result');
   await p.locator('#access-mode-toggle').click();await p.locator('#access-mode-dialog [data-access-mode="'+(mode==='voice'?'screen':'voice')+'"]').click();await p.waitForTimeout(250);assert.equal(await p.evaluate(()=>EyesAccess.mode),mode==='voice'?'screen':'voice');
   await p.setViewportSize({width:320,height:667});await fit();await audit(mode+'-mobile');checks.push(mode+' mode can be changed mid-session and the compact layout fits 320px');
   assert(!spoken.some(s=>s.includes('UI-only-test-value')));
   if(mode==='voice'){
    user=null;await p.goto(base+'/shop?guest=1');await p.waitForFunction(()=>EyesAccount.ready&&EyesAccount.user===null);await p.locator('#profile-dialog').waitFor();
    const mutations=await p.evaluate(async()=>{EyesApp.savePreferences();const status=document.getElementById('profile-save-status');let count=0;const observer=new MutationObserver(records=>{count+=records.length;});observer.observe(status,{childList:true,subtree:true,characterData:true});for(let i=0;i<3;i++)EyesApp.savePreferences();await new Promise(resolve=>setTimeout(resolve,0));observer.disconnect();return count;});
    assert.equal(mutations,0);checks.push('guest profile saves leave an unchanged status node untouched');
   }
   await context.close();
  }
  const after=await(await fetch(base+'/api/health')).json();assert.equal(after.budget.generation_attempts,before.budget.generation_attempts);assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:true,checks,audits,page_errors:errors,new_api_calls:0,scope:'Mocked account/photo responses, denied virtual camera and simulated speech in isolated contexts. Not a real recognition, microphone, speaker, or screen-reader usability evaluation.'},null,2));console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length,new_api_calls:0}));
 }finally{await browser?.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
