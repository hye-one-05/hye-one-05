// Context-aware repetition with synthetic speech, photos, accounts and devices.
// No real food judgment, provider request, microphone or physical camera is used.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const launch=JSON.parse(fs.readFileSync(path.join(root,'experiments/laptop_service/launch.json'),'utf8'));
const base=(process.env.EYES_TEST_URL||launch.url||'http://127.0.0.1:8788').replace(/\/$/,'');
const origin=new URL(base);
if(origin.protocol!=='http:'||!['127.0.0.1','localhost','[::1]'].includes(origin.hostname))throw Error('Use a loopback test origin.');
const out=path.resolve(process.env.EYES_TEST_OUT||path.join(root,'experiments/context_repeat_20261203'));
fs.mkdirSync(out,{recursive:true});
const checks=[],audits=[],layouts=[],errors=[],unexpected=[],external=[];
const candidates=[
 {id:'repeat_virtual_a',name:'반복 검사용 가상 과자 A',quantity:'80g',manufacturer:'가상 제조사'},
 {id:'repeat_virtual_b',name:'반복 검사용 가상 과자 B',quantity:'120g',manufacturer:'가상 제조사'}
];
const pending={analysis_id:'repeat_virtual_pending',source_mode:'capture_request',priority:'unknown',product_name:null,
 images:[{image_id:'repeat_virtual_frame',size:[640,480]}],evidence:[],allergen_results:[],front_candidates:candidates,
 needs_additional_image:true,requested_region:'제품명·맛·용량',catalog_lookup:{status:'identity_incomplete'},speech:'검사용 가상 상품 후보가 있어요.'};
const confirmed={analysis_id:'repeat_virtual_confirmed',source_mode:'label',priority:'contains',product_name:'반복 검사용 가상 과자 A',net_quantity:'80g',
 images:[{image_id:'repeat_virtual_frame',size:[640,480]}],evidence:[],front_candidates:[],
 allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'밀',decision:'MAY_CONTAIN'},{allergen:'땅콩',decision:'UNKNOWN'}],
 avoid_results:[{ingredient:'카페인',decision:'UNKNOWN'}],sugar:{value_g:2.4,basis:'100g당'},
 needs_additional_image:true,requested_region:'원재료·알레르기 표시',
 next_capture_instruction:'같은 검사용 상품의 뒷면 원재료·알레르기 표시를 렌즈 쪽으로 보여 주세요.',
 source_scope_note:'동작 검사용 가상 응답입니다. 실제 식품 표시가 아닙니다.',
 speech:'반복 검사용 가상 과자 A입니다. 가상 응답에서 우유 함유 표시와 밀 혼입 가능성 표시가 있어요. 땅콩과 카페인 관련 정보는 확인이 어려우니 주의해 주세요. 같은 가상 상품의 뒷면 원재료·알레르기 표시를 보여 주세요.'};
const longConfirmed={...confirmed,analysis_id:'repeat_virtual_long',speech:
 '반복 검사용 가상 과자 A입니다. '+
 '첫 번째 구간에서는 가상 시험용 우유 함유 표시를 안내해요. '+('확인한 문구와 확인하지 못한 항목을 구분해서 안내하고 있어요. '.repeat(5))+
 '둘째 구간에서는 가상 시험용 밀 혼입 가능성 표시를 안내해요. '+('상품의 실제 표시를 새로 판단한 것이 아닌 화면 동작 검사예요. '.repeat(5))+
 '셋째 구간에서는 가상 시험용 땅콩 정보 부족을 안내해요. '+('다음 촬영 행동을 알려드리는 시험용 문장이에요. '.repeat(4))};
const photo={name:'synthetic-repeat.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')};
let browser;
function save(extra={}){fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:false,base,checks,audits,layouts,page_errors:errors,unexpected_requests:unexpected,blocked_external_requests:external,...extra},null,2));}
function check(text){checks.push(text);save();}
async function fit(page,name){
 const state=await page.evaluate(()=>({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,innerWidth,innerHeight,
  frame:window.EyesPhonePreview?.active?EyesPhonePreview.rect:null,
  dialogs:[...document.querySelectorAll('dialog[open]')].map(n=>{const r=n.getBoundingClientRect();return {id:n.id,left:r.left,top:r.top,right:r.right,bottom:r.bottom};})}));
 layouts.push({name,...state});save();assert(state.width<=state.innerWidth+2&&state.height<=state.innerHeight+2,name+' outer overflow: '+JSON.stringify(state));
 if(state.frame)for(const d of state.dialogs)assert(d.left>=state.frame.left-2&&d.right<=state.frame.right+2&&d.top>=state.frame.top-2&&d.bottom<=state.frame.bottom+2,name+' dialog outside frame: '+JSON.stringify(d));
}
async function audit(page,name){
 if(!await page.evaluate(()=>Boolean(window.axe)))await page.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});
 const data=await page.evaluate(()=>axe.run());const issues=data.violations.map(x=>({id:x.id,targets:x.nodes.map(n=>n.target)}));
 audits.push({name,violations:issues});save();assert.deepEqual(issues,[],name+' axe violations');
}
async function fixture(mode){
 const context=await browser.newContext({viewport:{width:1440,height:810}}),page=await context.newPage();
 page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(e.message));
 let next={status:200,result:confirmed},photos=0,confirmations=0,frameChecks=0;
 await page.addInitScript(mode=>{
  sessionStorage.setItem('eyes-access-mode',mode);
  window.__speech=[];window.__utterances=[];window.__speechRequest=null;window.__holdIntro=false;window.__holdAll=false;
  window.__mediaCalls=[];window.__recognitions=[];window.__micStarts=0;window.__micActive=false;window.__denyCamera=true;window.__cancels=0;
  window.addEventListener('eyes-speech-requested',event=>window.__speechRequest={...event.detail});
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{
   getVoices:()=>[{name:'Synthetic Korean repeat voice',lang:'ko-KR',localService:true}],addEventListener(){},removeEventListener(){},resume(){},
   cancel(){window.__cancels++;},speak(u){
    const request=window.__speechRequest;const item={u,text:u.text,requestId:request?.requestId,purpose:request?.purpose||'guide'};
    window.__speech.push(item.text);window.__utterances.push(item);u.onstart?.();
    if(!window.__holdAll&&!(window.__holdIntro&&item.purpose==='camera-intro'))setTimeout(()=>u.onend?.(),20);
   }
  }});
  window.SpeechRecognition=class{constructor(){window.__recognitions.push(this);}start(){window.__micStarts++;window.__micActive=true;}abort(){window.__micActive=false;this.onend?.();}stop(){window.__micActive=false;this.onend?.();}};
  if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{}});
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async options=>{
   window.__mediaCalls.push(options);if(options.audio)throw Error('Real audio capture is prohibited.');
   if(window.__denyCamera)throw new DOMException('Synthetic permission denial','NotAllowedError');
   const c=document.createElement('canvas');c.width=640;c.height=480;const x=c.getContext('2d');x.fillStyle='white';x.fillRect(0,0,640,480);x.fillStyle='black';x.fillRect(80,90,480,300);x.fillStyle='white';x.font='30px sans-serif';x.fillText('SYNTHETIC REPEAT TEST',100,240);return c.captureStream(10);
  }});
  Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{configurable:true,value:async()=>[{kind:'videoinput',deviceId:'virtual_repeat_camera',label:'가상 시험 카메라'}]});
 },mode);
 await context.route('**/*',route=>{
  const request=route.request(),url=new URL(request.url());
  if(!['http:','https:'].includes(url.protocol))return route.continue();
  if(url.origin!==origin.origin){external.push(url.origin+url.pathname);return route.abort();}
  if(!url.pathname.startsWith('/api/'))return route.continue();
  if(url.pathname==='/api/health')return route.continue();
  if(url.pathname==='/api/samples')return route.fulfill({json:[]});
  if(url.pathname==='/api/account/me')return route.fulfill({json:{user:null}});
  if(url.pathname==='/api/guest/end'||url.pathname==='/api/account/logout')return route.fulfill({json:{ok:true}});
  if(url.pathname==='/api/camera-check'){frameChecks++;return route.fulfill({json:{code:'ready',ready:true,message:'가상 시험에서 글자가 보여요.'}});}
  if(url.pathname==='/api/analyze'){photos++;return route.fulfill({status:next.status,json:next.status===200?next.result:{detail:'가상 연결 오류입니다. 다시 확인해 주세요.'}});}
  if(url.pathname==='/api/confirm-product'){confirmations++;return route.fulfill({json:confirmed});}
  if(url.pathname==='/api/rephrase')return route.fulfill({json:next.result||confirmed});
  if(url.pathname.startsWith('/api/analysis-progress/'))return route.fulfill({json:{state:'running',message:'가상 확인 중이에요.'}});
  unexpected.push(request.method()+' '+url.pathname);return route.fulfill({status:400,json:{detail:'Unexpected repeat fixture route'}});
 });
 await page.goto(base+'/shop');await page.waitForFunction(()=>window.EyesAccount?.ready&&window.EyesPhonePreview);
 await page.waitForTimeout(240);
 return {context,page,mode,setNext(result,status=200){next={result,status};},get photos(){return photos;},get confirmations(){return confirmations;},get frameChecks(){return frameChecks;}};
}
async function lastSpeech(page){return page.evaluate(()=>window.__speech.at(-1)||'');}
async function repeat(page,dialog){
 const button=dialog?page.locator(dialog+' .phone-dialog-tools .view-audio-control[aria-label="안내 다시 듣기"]'):page.locator('#view-repeat-guide');
 await button.click();await page.waitForTimeout(180);return lastSpeech(page);
}
async function toggle(page,dialog){await page.locator(dialog?dialog+' .phone-dialog-tools [data-phone-preview-toggle]':'#phone-preview-toggle').click();await page.waitForTimeout(140);}
async function upload(f,result,status=200){f.setNext(result,status);await f.page.locator('#file-input').setInputFiles(photo);await f.page.locator('#analyze-button').click();await f.page.waitForFunction(()=>!EyesApp.working);}

(async()=>{
 const before=await(await fetch(base+'/api/health')).json();browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const f=await fixture('voice'),p=f.page;
  await p.locator('#nav-profile').click();await p.locator('#profile-dialog').waitFor();
  for(const value of ['우유','땅콩'])await p.locator('#allergen-options input[value="'+value+'"]').click();
  await p.locator('#profile-tab-food').click();await p.locator('#avoid').fill('카페인');await p.locator('#sugar-enabled').check();await p.locator('#sugar-limit').fill('7');
  await toggle(p,'#profile-dialog');let speech=await repeat(p,'#profile-dialog');
  assert(speech.includes('프로필 설정')&&speech.includes('우유, 땅콩')&&speech.includes('카페인')&&speech.includes('7'),speech);
  assert(!speech.startsWith('휴대폰 미리보기로 바꿨어요'),speech);
  await p.locator('#profile-tab-allergens').click();await p.locator('#allergen-options input[value="우유"]').uncheck();await p.locator('#allergen-options input[value="밀"]').check();
  speech=await repeat(p,'#profile-dialog');assert(speech.includes('현재 선택한 알레르기는 땅콩, 밀'),speech);
  check('profile repeat reads current selections, avoid ingredient and sugar value after layout and input changes');

  await p.locator('#voice-profile-open').click();await p.locator('#voice-profile-transcript').fill('호두');await p.locator('#voice-profile-check').click();
  await toggle(p,'#voice-profile-dialog');speech=await repeat(p,'#voice-profile-dialog');
  assert(speech.includes('호두')&&(/아직|적용|확인/.test(speech)),speech);
  assert(!await p.locator('#allergen-options input[value="호두"]').isChecked());
  await p.locator('#voice-profile-start').click();assert(await p.evaluate(()=>EyesProfileVoice.listening&&__micActive));
  speech=await repeat(p,'#voice-profile-dialog');assert.equal(await p.evaluate(()=>EyesProfileVoice.listening||__micActive),false);
  assert.equal(await p.evaluate(()=>__micStarts),1);assert(!speech.includes('듣고 있어요'),speech);
  check('voice-input repeat reads pending text without applying it and releases active simulated recognition before speech');
  await p.locator('#voice-profile-close').click();await p.locator('#profile-dialog-close').click();

  await upload(f,pending);await p.locator('#front-candidates-dialog').waitFor();assert.equal(f.confirmations,0);
  await toggle(p,'#front-candidates-dialog');speech=await repeat(p,'#front-candidates-dialog');
  for(const candidate of candidates)assert(speech.includes(candidate.name),speech);
  assert(!speech.includes('함유 표시'),speech);assert.equal(f.confirmations,0);
  await audit(p,'candidates-repeat');check('candidate repeat after view change names current candidates without confirming or making food claims');
  await p.locator('#front-candidates-list button').first().click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest?.analysis_id==='repeat_virtual_confirmed');
  assert.equal(f.confirmations,1);
  for(let i=0;i<2;i++){
   await toggle(p);speech=await repeat(p);for(const term of ['반복 검사용 가상 과자 A','우유','밀','땅콩'])assert(speech.includes(term),speech);
   assert(!speech.startsWith('휴대폰 미리보기로 바꿨어요')&&!speech.startsWith('PC 화면으로 돌아왔어요'),speech);
  }
  const caution=await p.locator('#warnings-panel').innerText();for(const term of ['우유','밀','땅콩'])assert(caution.includes(term),'Important caution missing from visible summary: '+caution);
  await audit(p,'result-repeat');check('result repeat reads product and all personal cautions after both phone and PC switches');

  await p.locator('#warnings-details-open').click();await p.locator('#warnings-details-dialog').waitFor();
  await toggle(p,'#warnings-details-dialog');speech=await repeat(p,'#warnings-details-dialog');
  for(const term of ['주의사항 전체','우유','밀','땅콩','카페인'])assert(speech.includes(term),speech);
  assert(speech.includes(await p.evaluate(()=>EyesSpeech.normalizeText(EyesResultDetails.detailsSpeech()))),speech);
  await fit(p,'warnings-details-repeat');await audit(p,'warnings-details-repeat');
  check('all-cautions dialog repeat reads its own current evidence and unknown items after layout switches');
  await p.locator('#warnings-details-close').click();

  await p.locator('#top-new-analysis').click();await upload(f,longConfirmed);await p.locator('#full-speech-open').click();await p.locator('#full-speech-dialog').waitFor();
  assert(await p.locator('#speech-page-next').isEnabled());await p.locator('#speech-page-next').click();
  const pageText=await p.locator('#speech-page').innerText(),normalized=await p.evaluate(t=>EyesSpeech.normalizeText(t),pageText);
  await toggle(p,'#full-speech-dialog');speech=await repeat(p,'#full-speech-dialog');assert(speech.includes(normalized),speech);
  check('full-guide repeat stays on the currently displayed page after view changes');await p.locator('#full-speech-dialog-close').click();

  await p.locator('#top-new-analysis').click();await upload(f,null,503);await p.locator('#error').waitFor();
  await toggle(p);speech=await repeat(p);assert(speech.includes('가상 연결 오류')&&(/다시|버튼/.test(speech)),speech);
  check('error repeat prioritizes the visible error and recovery actions over old results or layout announcements');

  await p.locator('#top-new-analysis').click();f.setNext(confirmed);
  await p.evaluate(()=>{window.__denyCamera=false;window.__holdIntro=true;EyesCameraQuality.measure=()=>({ready:true,code:'steady',message:'가상 시험 프레임',gray:new Uint8Array(192*144)});EyesCamera.open({auto:true});});
  await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled&&__utterances.some(x=>x.purpose==='camera-intro'));
  const photosBefore=f.photos;await p.waitForFunction(()=>window.__utterances.at(-1)?.purpose==='camera-intro');
  await p.evaluate(()=>window.__originalIntro=__utterances.filter(x=>x.purpose==='camera-intro').at(-1));
  await toggle(p,'#camera-dialog');await repeat(p,'#camera-dialog');
  await p.waitForTimeout(2200);assert.equal(f.photos,photosBefore);
  await p.evaluate(()=>{window.__originalIntro.u.onend?.();window.dispatchEvent(new CustomEvent('eyes-speech-state',{detail:{state:'ended',requestId:-123,purpose:'camera-intro'}}));});
  await p.waitForTimeout(1000);assert.equal(f.photos,photosBefore);
  await p.evaluate(()=>{const current=__utterances.filter(x=>x.purpose==='camera-intro').at(-1);current.u.onend?.();window.__holdAll=true;EyesApp.speakText('가상 시험의 다른 안내가 끝나기를 기다려요.',{purpose:'camera-hint'});});
  await p.waitForTimeout(1000);assert.equal(f.photos,photosBefore);
  await p.evaluate(()=>{window.__holdAll=false;__utterances.at(-1).u.onend?.();});
  await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest?.analysis_id==='repeat_virtual_confirmed');assert.equal(f.photos,photosBefore+1);
  check('camera repeat creates its own guarded introduction; stale or unrelated speech cannot unlock capture and all speech finishes first');
  await p.setViewportSize({width:390,height:844});await p.waitForTimeout(140);if(!await p.evaluate(()=>EyesPhonePreview.active))await toggle(p);await fit(p,'voice-phone-result');await audit(p,'voice-phone-result');
  await p.screenshot({path:path.join(out,'result-phone.png')});
  assert((await p.evaluate(()=>__mediaCalls)).every(x=>x.audio===false));assert.equal(await p.evaluate(()=>__micActive),false);
  const allVoice=await p.evaluate(()=>__speech.join(' '));assert(!/탭 키|엔터 키|컨트롤|방향키|스페이스|이스케이프|알트/.test(allVoice),allVoice);
  await f.context.close();

  const s=await fixture('screen');await upload(s,confirmed);await toggle(s.page);assert.equal(await s.page.evaluate(()=>__speech.length),0);
  speech=await repeat(s.page);assert(speech.includes('반복 검사용 가상 과자 A')&&speech.includes('땅콩'),speech);
  check('screen mode remains silent for view changes and results but explicit repeat reads the current result');
  await audit(s.page,'screen-explicit-repeat');await s.context.close();
  const after=await(await fetch(base+'/api/health')).json();assert.equal(after.budget.generation_attempts,before.budget.generation_attempts);
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(external,[]);
  save({passed:true,new_model_api_calls:0,real_camera_microphone_or_account_used:false,
   scope:'Synthetic browser responses, TTS, speech recognition and canvas media. Fixtures are fictional; this is not physical-camera, real-audio, screen-reader, medical or blind-user validation.'});
  console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length,new_model_api_calls:0}));
 }catch(error){save({error:error.message});throw error;}
 finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
