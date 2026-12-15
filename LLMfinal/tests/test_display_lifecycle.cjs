// Regression for view changes across native dialogs, speech, camera startup, and auth.
// Every browser request is fulfilled from local source or a synthetic API response.
// No web server, physical device, real account, recognition, or paid API is used.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const project=path.resolve(__dirname,'..'),base='http://127.0.0.1:48111',checks=[],errors=[],unexpected=[];
const pixel=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64');
const result={analysis_id:'virtual_display_lifecycle',source_mode:'capture_request',priority:'unknown',product_name:null,images:[],evidence:[],front_candidates:[],allergen_results:[],avoid_results:[],needs_additional_image:true,speech:'가상 화면 동작 확인입니다.',requested_region:'원재료·알레르기 표시'};
let browser;
async function fixture({entry=false,mode='screen',holdCamera=false}={}){
 const context=await browser.newContext({viewport:{width:1280,height:820}}),page=await context.newPage();page.setDefaultTimeout(12000);page.on('pageerror',error=>errors.push(error.message));
 let analyses=0,frames=0,logins=0,releaseLogin=null;
 await page.addInitScript(({mode,holdCamera})=>{
  sessionStorage.setItem('eyes-access-mode',mode);window.__life={utterances:[],requests:[],media:[],microphoneStarts:0,autoEnd:true,releaseMedia:null};
  window.addEventListener('eyes-speech-requested',event=>__life.requests.push(event.detail));
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{getVoices:()=>[{name:'Virtual lifecycle Korean',lang:'ko-KR',localService:true}],addEventListener(){},removeEventListener(){},resume(){},cancel(){},speak(utterance){const request=__life.requests.at(-1);__life.utterances.push({utterance,purpose:request?.purpose,requestId:request?.requestId});utterance.onstart?.();if(__life.autoEnd)setTimeout(()=>utterance.onend?.(),10);}}});
  window.SpeechRecognition=class{start(){__life.microphoneStarts++;}abort(){}stop(){this.onend?.();}};
  if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{}});
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async options=>{
   __life.media.push(options);if(options.audio)throw Error('Physical audio forbidden');
   const canvas=document.createElement('canvas');canvas.width=640;canvas.height=480;const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,640,480);ctx.fillStyle='black';ctx.fillRect(50,70,540,320);const stream=canvas.captureStream(10);
   if(holdCamera)await new Promise(resolve=>__life.releaseMedia=()=>resolve());return stream;
  }});
  Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{configurable:true,value:async()=>[]});
 },{mode,holdCamera});
 await context.route('**/*',async route=>{
  const url=new URL(route.request().url());if(url.origin!==base){unexpected.push(url.origin+url.pathname);return route.abort();}
  const pathname=url.pathname;
  if(pathname==='/api/health')return route.fulfill({json:{privacy_mode:'guest_memory_only_v1',allergens:['우유','대두','밀','땅콩'],external_ai_enabled:false,offline_demo:true}});
  if(pathname==='/api/account/me')return route.fulfill({json:{user:null}});
  if(pathname==='/api/samples')return route.fulfill({json:[]});
  if(['/api/guest/end','/api/account/logout'].includes(pathname))return route.fulfill({json:{ok:true}});
  if(pathname==='/api/account/login'){logins++;await new Promise(resolve=>releaseLogin=resolve);return route.fulfill({status:401,json:{detail:'가상 로그인 오류'}});}
  if(pathname==='/api/camera-check'){frames++;return route.fulfill({json:{ready:true,code:'ready',message:'가상 글자 확인'}});}
  if(pathname==='/api/analyze'){analyses++;return route.fulfill({json:result});}
  if(pathname==='/api/rephrase')return route.fulfill({json:result});
  if(pathname.startsWith('/api/analysis-progress/'))return route.fulfill({json:{state:'running',message:'가상 진행'}});
  if(pathname.startsWith('/api/')){unexpected.push(route.request().method()+' '+pathname);return route.fulfill({status:400,json:{detail:'Unexpected virtual route'}});}
  if(pathname==='/'||pathname==='/shop')return route.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync(path.join(project,'web',pathname==='/'?'welcome.html':'index.html'))});
  if(pathname.startsWith('/static/')){const name=pathname.slice('/static/'.length),file=path.resolve(project,'web',name);if(file.startsWith(path.resolve(project,'web')+path.sep)&&fs.existsSync(file))return route.fulfill({contentType:name.endsWith('.js')?'application/javascript; charset=utf-8':name.endsWith('.css')?'text/css; charset=utf-8':'application/octet-stream',body:fs.readFileSync(file)});}
  if(pathname.startsWith('/branding/'))return route.fulfill({contentType:'image/png',body:pixel});
  return route.fulfill({status:204,body:''});
 });
 await page.goto(base+(entry?'/':'/shop'));
 await page.waitForFunction(entry=>Boolean(window.EyesDisplaySettings)&&(entry?Boolean(window.EyesWelcome):Boolean(window.EyesAccount?.ready&&window.EyesCamera&&window.EyesLayout)),entry);await page.waitForTimeout(260);
 return {context,page,get analyses(){return analyses;},get frames(){return frames;},get logins(){return logins;},releaseLogin(){releaseLogin?.();}};
}
async function chooseSettings(page,opener){
 await opener.click();await page.locator('#display-settings-dialog').waitFor();await page.locator('[data-contrast-choice="high"]').click();await page.locator('[data-text-scale-choice="200"]').click();await page.locator('#display-settings-close').click();
}
(async()=>{browser=await chromium.launch({channel:'chrome',headless:true});try{
 const welcome=await fixture({entry:true,mode:'voice'}),p=welcome.page;await p.locator('#entry-mode-voice').click();await p.locator('#entry-login').click();
 // Before the fix, focus hints from either inside settings or its return button
 // replaced lastSpeech with "보기 설정 열기 버튼..." and poisoned Repeat.
 await p.evaluate(()=>{document.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true}));document.getElementById('display-settings-open').click();});await p.waitForTimeout(200);await p.locator('#display-settings-close').click();await p.waitForTimeout(800);await p.evaluate(()=>EyesWelcome.repeat());
 const repeated=await p.evaluate(()=>__life.utterances.at(-1).utterance.text);assert.match(repeated,/로그인 화면|아이디와 비밀번호/);assert.doesNotMatch(repeated,/보기 설정 열기 버튼/);checks.push('Welcome Repeat preserves login guidance after keyboard-driven settings and return focus.');
 await p.locator('#entry-username').fill('synthetic_login');await p.locator('#entry-password').fill('VirtualOnly!NeverRead42');await p.locator('#entry-submit').click();await p.waitForFunction(()=>document.getElementById('entry-submit').disabled);assert.equal(await p.locator('#display-settings-open').isEnabled(),true);assert.equal(await p.locator('#view-stop-voice').isEnabled(),true);
 await chooseSettings(p,p.locator('#display-settings-open'));assert.equal(await p.locator('#entry-password').inputValue(),'VirtualOnly!NeverRead42');assert.equal(welcome.logins,1);assert.equal(await p.evaluate(()=>document.activeElement.id),'display-settings-open');welcome.releaseLogin();await p.waitForFunction(()=>!document.getElementById('entry-submit').disabled);assert(!await p.evaluate(()=>__life.utterances.some(x=>x.utterance.text.includes('VirtualOnly!NeverRead42'))));checks.push('Pending welcome login keeps view and stop controls enabled without changing submitted fields.');await welcome.context.close();

 const screen=await fixture({entry:true}),s=screen.page;await s.locator('#entry-mode-screen').click();const silentBefore=await s.evaluate(()=>__life.utterances.length);await chooseSettings(s,s.locator('#display-settings-open'));await s.waitForTimeout(220);assert.equal(await s.evaluate(()=>__life.utterances.length),silentBefore);checks.push('Screen mode remains silent when opening, changing, and closing display settings.');await screen.context.close();

 const microphone=await fixture({mode:'voice'}),m=microphone.page;await m.locator('#nav-profile').click();await m.locator('#voice-profile-open').click();await m.locator('#voice-profile-start').click();await m.waitForFunction(()=>EyesProfileVoice.listening);const spokenBefore=await m.evaluate(()=>__life.utterances.length);
 await chooseSettings(m,m.locator('#voice-profile-dialog [data-display-settings-open]'));await m.waitForTimeout(220);assert.equal(await m.evaluate(()=>EyesProfileVoice.listening),true);assert.equal(await m.evaluate(()=>__life.utterances.length),spokenBefore);assert.equal(await m.evaluate(()=>document.activeElement.closest('dialog').id),'voice-profile-dialog');await m.locator('#voice-profile-dialog [aria-label="음성 중지"]').click();assert.equal(await m.evaluate(()=>EyesProfileVoice.listening),false);assert.equal(await m.evaluate(()=>__life.microphoneStarts),1);checks.push('View settings preserve a virtual microphone session, block TTS, and return to its dialog.');await microphone.context.close();

 const camera=await fixture({mode:'voice',holdCamera:true}),c=camera.page;
 await c.evaluate(()=>{__life.autoEnd=false;EyesCameraQuality.measure=()=>({ready:true,gray:new Uint8Array(192*144),code:'steady',message:'가상 안정 프레임'});EyesCamera.open({auto:true});});await c.waitForFunction(()=>Boolean(__life.releaseMedia));await c.locator('#camera-dialog [data-display-settings-open]').click();await c.waitForTimeout(180);
 await c.locator('[data-text-scale-choice="200"]').click();await c.locator('[data-contrast-choice="high"]').click();await c.evaluate(()=>__life.releaseMedia());await c.waitForFunction(()=>!document.getElementById('camera-capture').disabled);await c.waitForTimeout(160);
 assert.equal(await c.locator('#display-settings-dialog').evaluate(node=>node.open),true);assert.equal(await c.evaluate(()=>__life.requests.some(x=>x.purpose==='camera-intro')),false);assert.equal(camera.analyses,0);assert.equal(await c.evaluate(()=>__life.media.length),1);checks.push('Camera connection finishes behind settings without interrupting it or capturing a photo.');
 await c.locator('#display-settings-close').click();await c.waitForFunction(()=>EyesApp.speechPurpose==='camera-intro'&&EyesApp.voiceState==='speaking');assert.equal(await c.evaluate(()=>document.activeElement.closest('dialog').id),'camera-dialog');for(let i=0;i<40&&camera.frames===0;i++)await c.waitForTimeout(100);assert(camera.frames>0);await c.waitForTimeout(900);assert.equal(camera.analyses,0);
 await c.evaluate(()=>__life.utterances.findLast(x=>x.requestId===EyesApp.speechRequestId).utterance.onend());await c.waitForFunction(()=>EyesApp.latest?.analysis_id==='virtual_display_lifecycle');assert.equal(camera.analyses,1);assert.equal(await c.evaluate(()=>__life.media.some(x=>x.audio)),false);checks.push('Deferred camera introduction resumes on return and one auto-capture waits until it finishes.');await camera.context.close();

 const account=await fixture(),a=account.page;await a.locator('#account-open').click();await a.locator('#account-username').fill('synthetic_account');await a.locator('#account-password').fill('VirtualOnlyAccount42');await a.locator('#account-submit').click();await a.waitForFunction(()=>document.getElementById('account-submit').disabled);
 const accountView=a.locator('#account-dialog [data-display-settings-open]');assert.equal(await accountView.isEnabled(),true);assert.equal(await a.locator('#account-dialog [aria-label="음성 중지"]').isEnabled(),true);await chooseSettings(a,accountView);assert.equal(await a.locator('#account-password').inputValue(),'VirtualOnlyAccount42');assert.equal(await a.locator('#account-dialog').evaluate(node=>node.open),true);assert.equal(account.logins,1);account.releaseLogin();await a.waitForFunction(()=>!document.getElementById('account-submit').disabled);checks.push('Pending in-page authentication also keeps nested view and audio controls available.');await account.context.close();
 const cleaned=await fixture({mode:'voice'}),u=cleaned.page;
 await u.evaluate(()=>render({analysis_id:'virtual_clean_result',source_mode:'label',priority:'contains',product_name:'가상 표시 과자',net_quantity:'50g',images:[],evidence:[],front_candidates:[],allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'밀',decision:'MAY_CONTAIN'}],avoid_results:[],sugar:{value_g:2.4,basis:'50g당'},sugar_comparison:{decision:'WITHIN_LIMIT',value_g_per_100g:4.8,limit_g_per_100g:10},needs_additional_image:true,requested_region:'원재료·알레르기 표시',speech:'가상 표시 과자입니다. 우유 함유와 밀 혼입 가능성을 확인했어요.'}));
 for(const selector of ['.hero','.journey','.dashboard-notes','.presets','#quick-voice-profile','#replay','#new-analysis','#decisions','#warning-text','#warning-pages'])assert.equal(await u.locator(selector).count(),0,selector+' must not survive as hidden duplicate UI');
 assert.match(await u.locator('#warnings-summary').innerText(),/우유/);assert.match(await u.locator('#warnings-summary').innerText(),/밀/);assert.match(await u.locator('#warnings-summary').innerText(),/4\.8g/);assert(await u.locator('#speech-text').evaluate(node=>node.getBoundingClientRect().height+1>=parseFloat(getComputedStyle(node).lineHeight)),'Result description must not shrink to zero height.');
 await u.locator('#speak').click();await u.waitForFunction(()=>__life.utterances.at(-1)?.utterance.text.includes('가상 표시 과자'));assert.equal(await u.locator('#additional-camera').isVisible(),true);
 await u.locator('#warnings-details-open').click();assert.match(await u.locator('#warnings-details-list').innerText(),/함유 표시 확인/);assert.match(await u.locator('#warnings-details-list').innerText(),/혼입 가능성 표시 확인/);await u.locator('#warnings-details-close').click();
 await u.locator('#nav-profile').click();await u.locator('#profile-tab-food').click();assert.match(await u.locator('#sugar-fields').textContent(),/100g당으로 환산/);assert.equal(await u.locator('#voice-profile-open').isVisible(),true);await u.locator('#profile-dialog-close').click();
 await u.screenshot({path:path.join(project,'.local/ponytail_ui_20261210/result-desktop.png')});
 await u.setViewportSize({width:320,height:667});await chooseSettings(u,u.locator('#display-settings-open'));assert(await u.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));assert.equal(await u.locator('#phone-preview-toggle').isVisible(),true);await u.screenshot({path:path.join(project,'.local/ponytail_ui_20261210/result-320-200.png')});
 await u.addScriptTag({path:path.join(project,'.local/a11y-tools/axe.min.js')});const accessibility=await u.evaluate(()=>axe.run());assert.deepEqual(accessibility.violations.map(x=>x.id),[]);
 await u.locator('#top-new-analysis').click();assert.equal(await u.locator('#result').isVisible(),false);assert.equal(cleaned.analyses,0);assert.equal(await u.evaluate(()=>__life.microphoneStarts),0);checks.push('Removed legacy UI stays absent while results, source details, profile voice entry, 100g guidance, reset, phone preview, 200% text and accessibility remain usable.');await cleaned.context.close();
 assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);console.log(JSON.stringify({passed:true,checks:checks.length,new_model_api_calls:0,real_api_requests:0,real_camera_microphone_or_account_used:false,scope:'All HTML and resources intercepted from local source; synthetic API, canvas streams, recognition, and speech lifecycle only.'}));
 }finally{await browser.close();}})().catch(error=>{console.error(error.stack);process.exitCode=1;});
