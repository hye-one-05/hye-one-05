// Same-document preview and pointer interaction. All food/account/device states are synthetic.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const rt='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies';
const {chromium}=require(rt+'/node/node_modules/playwright');
const base=process.env.EYES_TEST_URL||'http://127.0.0.1:8786';
const out=path.resolve(process.env.EYES_TEST_OUT||path.join(__dirname,'../experiments/phone_preview_20261203'));
fs.mkdirSync(out,{recursive:true});
const checks=[],audits=[],layouts=[],skipLinks=[],errors=[],unexpected=[],external=[];
const sizes=[{width:1440,height:810},{width:1440,height:900},{width:1280,height:600},{width:390,height:844},{width:320,height:667}];
const pending={analysis_id:'preview_synthetic_pending',source_mode:'capture_request',priority:'unknown',product_name:null,images:[{image_id:'synthetic',size:[640,480]}],evidence:[],allergen_results:[],front_candidates:[{id:'preview_fake_a',name:'동작 검사용 가상 과자 A',quantity:'80g',manufacturer:'가상 제조사'},{id:'preview_fake_b',name:'동작 검사용 가상 과자 B',quantity:'120g',manufacturer:'가상 제조사'}],needs_additional_image:true,requested_region:'원재료·알레르기 표시',catalog_lookup:{status:'identity_incomplete'},speech:'가상 상품 후보를 선택해 주세요.'};
const confirmed={...pending,analysis_id:'preview_synthetic_confirmed',source_mode:'catalog',product_name:'동작 검사용 가상 과자 A',net_quantity:'80g',front_candidates:[],priority:'contains',allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'땅콩',decision:'UNKNOWN'},{allergen:'밀',decision:'CONTAINS'}],speech:'동작 검사용 가상 과자 A입니다. 가상 응답에는 우유와 밀 함유 표시가 있습니다. 땅콩 정보는 확인하기 어려워요.',next_capture_instruction:'같은 가상 상품의 뒷면 원재료·알레르기 표시를 렌즈 쪽으로 보여 주세요.'};
let browser,p,analyzeCount=0,confirmCount=0,releaseAnalysis=null;
function save(extra={}){fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:false,base,checks,audits,layouts,skip_link_checks:skipLinks,page_errors:errors,unexpected_requests:unexpected,blocked_external_requests:external,...extra},null,2));}
function check(name){checks.push(name);save();}
async function fit(name,dialog){
 const x=await p.evaluate(({name,dialog})=>{
  const frame=EyesPhonePreview.rect,active=EyesPhonePreview.active;
  const body=document.body.getBoundingClientRect(),d=dialog?document.querySelector(dialog)?.getBoundingClientRect():null;
  const box=r=>r?{left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height}:null;
  return {name,viewport:{width:innerWidth,height:innerHeight},active,frame,body:box(body),dialog:box(d),outer:{width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight}};
 },{name,dialog});
 layouts.push(x);save();
 assert(x.outer.width<=x.viewport.width+2&&x.outer.height<=x.viewport.height+2,'Outer viewport overflow: '+JSON.stringify(x));
 if(x.active){
  for(const key of ['left','top','right','bottom'])assert(Math.abs(x.body[key]-x.frame[key])<=3,'Phone body differs from frame: '+JSON.stringify(x));
  if(x.dialog)assert(x.dialog.left>=x.frame.left-2&&x.dialog.right<=x.frame.right+2&&x.dialog.top>=x.frame.top-2&&x.dialog.bottom<=x.frame.bottom+2,'Modal outside phone frame: '+JSON.stringify(x));
 }
}
async function audit(name){
 if(!await p.evaluate(()=>Boolean(window.axe)))await p.addScriptTag({path:path.join(__dirname,'../.local/a11y-tools/axe.min.js')});
 const a=await p.evaluate(()=>axe.run());audits.push({name,violations:a.violations.map(x=>({id:x.id,nodes:x.nodes.map(n=>({target:n.target,html:n.html}))}))});save();assert.deepEqual(audits.at(-1).violations,[],name);
}
async function targets(name,scope='body'){
 const small=await p.evaluate(scope=>Array.from(document.querySelector(scope).querySelectorAll('button:not(:disabled),label:has(input[type=checkbox]),input:not([type=checkbox]):not([type=file]):not([type=hidden]),select,textarea')).filter(n=>n.getClientRects().length&&!n.closest('[hidden]')&&!n.classList.contains('sr-only')).map(n=>({id:n.id,text:(n.getAttribute('aria-label')||n.innerText||'').slice(0,80),width:n.getBoundingClientRect().width,height:n.getBoundingClientRect().height})).filter(n=>n.width<43.5||n.height<43.5),scope);
 assert.deepEqual(small,[],name+' touch targets below 44px: '+JSON.stringify(small));
}
async function skipLink(name){
 const result=await p.evaluate(name=>{
  const skip=document.querySelector('.skip-link'),logo=document.querySelector('.brand img');
  if(!skip||!logo)return {name,present:false};
  const s=skip.getBoundingClientRect(),l=logo.getBoundingClientRect(),front=document.elementFromPoint(l.left+l.width/2,l.top+l.height/2);
  return {name,present:true,focused:skip===document.activeElement,top:s.top,bottom:s.bottom,logo_unobstructed:Boolean(logo.closest('.brand')?.contains(front)),front_element:front?.tagName};
 },name);
 skipLinks.push(result);save();assert(result.present,name+' skip link missing');assert(!result.focused&&result.top<0&&result.bottom<0,name+' default skip link is visible over the logo: '+JSON.stringify(result));assert(result.logo_unobstructed,name+' logo is obstructed: '+JSON.stringify(result));
}
async function activeDialogToggle(){const id=await p.evaluate(()=>document.activeElement?.closest('dialog[open]')?.id||Array.from(document.querySelectorAll('dialog[open]')).at(-1)?.id);return p.locator('#'+id+' .phone-dialog-tools [data-phone-preview-toggle]');}
async function toggle(on,dialog){
 if(await p.evaluate(()=>EyesPhonePreview.active)!==on){const button=typeof dialog==='string'?p.locator(dialog+' .phone-dialog-tools [data-phone-preview-toggle]'):dialog?await activeDialogToggle():p.locator('#phone-preview-toggle');await button.click();await p.waitForTimeout(100);}
 assert.equal(await p.evaluate(()=>EyesPhonePreview.active),on);
 assert.equal(await p.locator('iframe').count(),0);
}
async function layoutsFor(name,dialog){
 const before=await p.evaluate(()=>window.EyesApp?{profile:EyesApp.profile(),id:EyesApp.latest?.analysis_id}:null);
 for(const size of sizes){await p.setViewportSize(size);await p.waitForTimeout(110);await toggle(true,dialog);await fit(name,dialog);await targets(name,dialog||'body');}
 if(before)assert.deepEqual(await p.evaluate(()=>({profile:EyesApp.profile(),id:EyesApp.latest?.analysis_id})),before,name+' resize must preserve state');
 await p.setViewportSize(sizes[0]);await p.waitForTimeout(100);
}
(async()=>{
 const before=await(await fetch(base+'/api/health')).json();
 browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const context=await browser.newContext({viewport:sizes[0]});p=await context.newPage();p.setDefaultTimeout(15000);p.on('pageerror',e=>errors.push(e.message));
  await p.addInitScript(()=>{
   window.__speech=[];window.__mediaCalls=[];window.__streams=[];window.__stops=0;window.__denyCamera=false;window.__micStarts=0;window.__micActive=false;window.__recognitions=[];window.__cancelCount=0;
   window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
   speechSynthesis.getVoices=()=>[{name:'Synthetic Korean',lang:'ko-KR',localService:true}];speechSynthesis.cancel=()=>{window.__cancelCount++;};
   speechSynthesis.speak=u=>{window.__speech.push(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),5);};
   window.SpeechRecognition=class{constructor(){window.__recognitions.push(this);}start(){window.__micStarts++;window.__micActive=true;}abort(){window.__micActive=false;this.onend?.();}stop(){window.__micActive=false;this.onend?.();}};
   Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async options=>{
    window.__mediaCalls.push(options);if(window.__denyCamera)throw new DOMException('synthetic denial','NotAllowedError');
    const canvas=document.createElement('canvas');canvas.width=640;canvas.height=480;const c=canvas.getContext('2d');
    c.fillStyle='#fff';c.fillRect(0,0,640,480);c.fillStyle='#111';c.font='32px sans-serif';c.fillText('SYNTHETIC PREVIEW ONLY',60,200);
    const stream=canvas.captureStream(10);for(const t of stream.getTracks()){const stop=t.stop.bind(t);t.stop=()=>{window.__stops++;stop();};}window.__streams.push(stream);return stream;
   }});
   navigator.mediaDevices.enumerateDevices=async()=>[{kind:'videoinput',deviceId:'synthetic_camera',label:'가상 카메라'}];
  });
  await p.route('**/*',async r=>{
   const u=new URL(r.request().url());if(u.origin!==new URL(base).origin){external.push(u.origin);return r.abort();}
   if(!u.pathname.startsWith('/api/'))return r.continue();
   if(u.pathname==='/api/health')return r.continue();
   if(u.pathname==='/api/samples')return r.fulfill({json:[]});
   if(u.pathname==='/api/account/me')return r.fulfill({json:{user:null}});
   if(u.pathname==='/api/account/login')return r.fulfill({status:401,json:{detail:'가상 로그인 확인이 필요해요.'}});
   if(u.pathname==='/api/account/logout'||u.pathname==='/api/guest/end')return r.fulfill({json:{ok:true}});
   if(u.pathname==='/api/camera-check')return r.fulfill({json:{code:'synthetic_wait',ready:false,message:'가상 촬영 프레임을 유지하고 있어요.'}});
   if(u.pathname.startsWith('/api/analysis-progress/'))return r.fulfill({json:{state:'running',message:'가상 분석을 기다리고 있어요.'}});
   if(u.pathname==='/api/analyze'){analyzeCount++;await new Promise(resolve=>releaseAnalysis=resolve);return r.fulfill({json:pending});}
   if(u.pathname==='/api/confirm-product'){confirmCount++;return r.fulfill({json:confirmed});}
   unexpected.push({path:u.pathname,method:r.request().method()});return r.fulfill({status:400,json:{detail:'Unexpected synthetic test route'}});
  });
  await p.goto(base);await p.locator('#phone-preview-toggle').waitFor();
  await fit('welcome-default');await toggle(true);await layoutsFor('welcome-mode');await audit('welcome-phone');
  await p.screenshot({path:path.join(out,'welcome-phone.png')});check('top preview toggle uses one document and fits welcome at five viewports');
  await p.locator('#entry-mode-voice').click();await p.locator('#view-repeat-guide').click();assert((await p.evaluate(()=>__speech.at(-1))).includes('로그인 없이'));
  const cancels=await p.evaluate(()=>__cancelCount);await p.locator('#view-stop-voice').click();assert((await p.evaluate(()=>__cancelCount))>cancels);check('welcome repeat and stop controls work by mouse');
  await p.locator('#entry-login').click();await p.locator('#entry-username').fill('ui_preview');await p.locator('#entry-password').fill('SYNTHETIC_PRIVATE_PASSWORD');
  await layoutsFor('sign-in');await audit('sign-in-phone');await p.locator('#entry-submit').click();await p.waitForFunction(()=>document.getElementById('entry-status').textContent.includes('가상 로그인 확인'));
  assert(!(await p.evaluate(()=>__speech.join(' '))).includes('SYNTHETIC_PRIVATE_PASSWORD'));assert.equal(await p.locator('#entry-password').inputValue(),'');await p.locator('#entry-back').click();check('pointer sign-in failure preserves layout and never speaks the password');
  await p.locator('#entry-guest').click();await p.waitForURL('**/shop*');await p.locator('#profile-dialog').waitFor();
  assert(await p.evaluate(()=>EyesPhonePreview.active));assert.equal(await p.locator('iframe').count(),0);
  for(const value of ['우유','땅콩','밀'])await p.locator('#allergen-options input[value="'+value+'"]').click();
  await p.locator('#profile-tab-food').click();await p.locator('#avoid').fill('카페인');await p.locator('#profile-tab-allergens').click();
  const profile=await p.evaluate(()=>EyesApp.profile());assert.deepEqual(profile.allergens,['우유','땅콩','밀']);
  await toggle(false,true);await toggle(true,true);assert.deepEqual(await p.evaluate(()=>EyesApp.profile()),profile);
  await layoutsFor('profile','#profile-dialog');await audit('profile-phone');check('preview survives navigation and profile edits, modal switching preserves selections');
  const position=await p.evaluate(()=>{const node=document.getElementById('profile-register'),b=node.getBoundingClientRect(),f=EyesPhonePreview.rect;return {actual:EyesAccess.position(node),expected:'화면 '+((b.top+b.height/2-f.top)/f.height<.34?'위쪽':(b.top+b.height/2-f.top)/f.height>.67?'아래쪽':'중간')+' '+((b.left+b.width/2-f.left)/f.width<.34?'왼편':(b.left+b.width/2-f.left)/f.width>.67?'오른편':'가운데')};});
  assert.equal(position.actual,position.expected);check('spoken positions are relative to the phone frame');
  await p.evaluate(()=>EyesCameraQuality.measure=()=>({ready:false,code:'synthetic_wait',message:'가상 프레임을 유지해요.',gray:new Uint8Array(192*144)}));
  await p.locator('#profile-register').click();await p.locator('#camera-dialog').waitFor();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);
  const devices=await p.evaluate(()=>({calls:__mediaCalls.length,stops:__stops,epoch:EyesApp.epoch}));await toggle(false,true);await toggle(true,true);
  assert.deepEqual(await p.evaluate(()=>({calls:__mediaCalls.length,stops:__stops,epoch:EyesApp.epoch})),devices);
  assert(await p.evaluate(()=>__streams.at(-1).getVideoTracks()[0].readyState==='live'));await layoutsFor('camera','#camera-dialog');await audit('camera-phone');check('active synthetic camera and epoch survive view changes without another stream');
  await p.locator('#camera-capture').click();await p.waitForFunction(()=>EyesApp.working);await p.waitForFunction(()=>document.getElementById('busy').hidden===false);
  const analysisEpoch=await p.evaluate(()=>EyesApp.epoch);await toggle(false);await toggle(true);assert.equal(await p.evaluate(()=>EyesApp.epoch),analysisEpoch);assert.equal(analyzeCount,1);
  assert(releaseAnalysis);releaseAnalysis();await p.locator('#front-candidates-dialog').waitFor();assert.equal(confirmCount,0);check('in-flight analysis survives preview switches without a replacement request');
  await layoutsFor('candidates','#front-candidates-dialog');await audit('candidates-phone');await p.locator('#front-candidates-list button').first().click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest?.source_mode==='catalog');assert.equal(confirmCount,1);check('pointer candidate selection confirms exactly once');
  const id=await p.evaluate(()=>EyesApp.latest.analysis_id);await toggle(false);await fit('result-default');await skipLink('result-default');await toggle(true);await layoutsFor('result');await skipLink('result-phone');assert.equal(await p.evaluate(()=>EyesApp.latest.analysis_id),id);await audit('result-phone');
  await p.screenshot({path:path.join(out,'result-phone.png')});check('result and profile remain intact at five sizes and while returning to PC');
  const spokenBefore=await p.evaluate(()=>__speech.length);await p.locator('#view-repeat-guide').click();assert((await p.evaluate(()=>__speech.length))>spokenBefore);await p.locator('#view-stop-voice').click();check('main result repeat and stop buttons work by mouse');
  await p.evaluate(()=>window.__denyCamera=true);await p.locator('#additional-camera').click();await p.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('카메라 권한'));
  await fit('camera-permission-error','#camera-dialog');await targets('camera-permission-error','#camera-dialog');await audit('camera-permission-error');await p.locator('#camera-close').click();assert.equal(await p.evaluate(()=>EyesApp.latest.analysis_id),id);check('additional capture denial offers mouse fallback and preserves the result');
  for(const size of sizes.slice(3)){
   await p.setViewportSize(size);await p.waitForTimeout(100);await toggle(false);await fit('native-mobile-result');await audit('native-mobile-'+size.width);await toggle(true);await fit('native-mobile-phone-result');
  }
  assert.equal(await p.evaluate(()=>__micStarts),0);await p.setViewportSize(sizes[0]);await p.waitForTimeout(100);
  await p.locator('#nav-profile').click();await p.locator('#voice-profile-open').click();await p.locator('#voice-profile-start').click();assert(await p.evaluate(()=>EyesProfileVoice.listening&&__micActive));
  const micBefore=await p.evaluate(()=>({instances:__recognitions.length,starts:__micStarts,speech:__speech.length}));await toggle(false,'#voice-profile-dialog');await toggle(true,'#voice-profile-dialog');
  assert.deepEqual(await p.evaluate(()=>({instances:__recognitions.length,starts:__micStarts,speech:__speech.length})),micBefore);assert(await p.evaluate(()=>EyesProfileVoice.listening&&__micActive));
  const speechBeforeStop=await p.evaluate(()=>__speech.length);await p.locator('#voice-profile-dialog .phone-dialog-tools .view-audio-control[aria-label="음성 중지"]').click();assert.equal(await p.evaluate(()=>__micActive||EyesProfileVoice.listening),false);
  await p.waitForTimeout(120);assert.equal(await p.evaluate(()=>__speech.length),speechBeforeStop,'Stop must not restart TTS through a stale microphone status.');assert(!(await p.locator('#voice-profile-status').innerText()).includes('듣고 있어요'));
  await fit('voice-profile','#voice-profile-dialog');await targets('voice-profile','#voice-profile-dialog');await audit('voice-profile-phone');await p.locator('#voice-profile-close').click();await p.locator('#profile-dialog-close').click();
  check('preview preserves explicitly started synthetic speech recognition; modal stop releases it without echo');
  const speech=await p.evaluate(()=>__speech.join(' '));assert(!/탭 키|엔터 키|컨트롤|방향키|스페이스|이스케이프|알트/.test(speech),'Pointer onboarding still contains keyboard-first directions.');
  assert.equal(await p.evaluate(()=>__micStarts),1);assert((await p.evaluate(()=>__mediaCalls)).every(x=>x.audio===false));assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(external,[]);
  check('default skip link stays outside the screen and never obscures the logo');
  const touchContext=await browser.newContext({viewport:{width:390,height:844},hasTouch:true,isMobile:true});
  p=await touchContext.newPage();p.setDefaultTimeout(15000);p.on('pageerror',e=>errors.push(e.message));
  const touchPointerTypes=[];let plannedTaps=0;
  await p.exposeFunction('__recordPhoneTouch',type=>touchPointerTypes.push(type));
  async function tap(target){plannedTaps++;await (typeof target==='string'?p.locator(target):target).tap();}
  await p.addInitScript(()=>{
   window.__touchTypes=[];window.__touchSpeech=[];window.__touchMedia=[];window.__touchMicStarts=0;
   document.addEventListener('pointerdown',event=>{window.__touchTypes.push(event.pointerType);window.__recordPhoneTouch(event.pointerType);},true);
   window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};speechSynthesis.getVoices=()=>[{name:'Synthetic Korean',lang:'ko-KR',localService:true}];speechSynthesis.cancel=()=>{};speechSynthesis.speak=u=>{window.__touchSpeech.push(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),5);};
   window.SpeechRecognition=class{start(){window.__touchMicStarts++;throw Error('No real microphone in touch tests');}abort(){}stop(){}};
   Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async options=>{window.__touchMedia.push(options);throw new DOMException('synthetic permission denial','NotAllowedError');}});
  });
  await p.route('**/*',r=>{
   const u=new URL(r.request().url());if(u.origin!==new URL(base).origin){external.push(u.origin);return r.abort();}
   if(!u.pathname.startsWith('/api/'))return r.continue();
   if(u.pathname==='/api/health')return r.continue();
   if(u.pathname==='/api/samples')return r.fulfill({json:[]});
   if(u.pathname==='/api/account/me')return r.fulfill({json:{user:null}});
   if(u.pathname==='/api/account/logout'||u.pathname==='/api/guest/end')return r.fulfill({json:{ok:true}});
   unexpected.push({path:u.pathname,method:r.request().method()});return r.fulfill({status:400,json:{detail:'Unexpected touch test route'}});
  });
  await p.goto(base);await tap('#phone-preview-toggle');assert(await p.evaluate(()=>EyesPhonePreview.active));
  await tap('#entry-mode-screen');await tap('#entry-guest');await p.waitForURL('**/shop*');await p.locator('#profile-dialog').waitFor();assert(await p.evaluate(()=>EyesPhonePreview.active));
  for(const value of ['우유','땅콩'])await tap(p.locator('#allergen-options label').filter({hasText:new RegExp('^'+value+'$')}));
  await tap('#profile-dialog .phone-dialog-tools [data-phone-preview-toggle]');await tap('#profile-dialog .phone-dialog-tools [data-phone-preview-toggle]');assert.deepEqual(await p.evaluate(()=>EyesApp.profile().allergens),['우유','땅콩']);
  await tap('#profile-register');await p.locator('#camera-dialog').waitFor();await p.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('카메라 권한'));
  await tap('#camera-close');await fit('touch-native-phone');await targets('touch-native-phone');await skipLink('touch-native-phone');await audit('touch-guest-phone');
  const touchState=await p.evaluate(()=>({pointer_types:__touchTypes,speech_count:__touchSpeech.length,mic_starts:__touchMicStarts,media:__touchMedia,max_touch_points:navigator.maxTouchPoints}));
  touchState.last_document_pointer_types=touchState.pointer_types;touchState.pointer_types=touchPointerTypes;touchState.planned_tap_actions=plannedTaps;save({touch_emulation:touchState});
  assert(touchState.max_touch_points>0);assert.equal(touchPointerTypes.length,plannedTaps,'Every planned tap should be observed across navigation.');assert(touchPointerTypes.every(x=>x==='touch'));assert.equal(touchState.speech_count,0);assert.equal(touchState.mic_starts,0);assert(touchState.media.every(x=>x.audio===false));
  check('Chrome touch emulation uses tap events for preview, mode, guest, profile selection and save without keyboard navigation');
  await touchContext.close();
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(external,[]);
  const after=await(await fetch(base+'/api/health')).json();assert.equal(after.budget.generation_attempts,before.budget.generation_attempts);
  check('pointer-only guidance, native mobile layouts and no unintended microphone or model calls');
  save({passed:true,new_model_api_calls:0,synthetic_analyze_calls:analyzeCount,synthetic_confirm_calls:confirmCount,touch_emulation:touchState,real_camera_microphone_or_account_used:false,scope:'Same-document layout, mouse and Chrome-emulated touch interactions, and synthetic device/API/TTS states only. Not Android integration, real touch hardware, recognition, audio, or blind-user usability validation.'});
  console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length,layouts:layouts.length,new_model_api_calls:0}));
 }catch(error){save({error:error.message});if(p)await p.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});throw error;}
 finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
