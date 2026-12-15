// Keyboard-only journeys with isolated account/product responses and virtual media.
// This verifies UI sequencing, not real recognition, sound, screen readers or users.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const launch=JSON.parse(fs.readFileSync(path.join(root,'experiments/laptop_service/launch.json'),'utf8'));
const base=(process.env.EYES_TEST_URL||launch.url||'http://127.0.0.1:8785').replace(/\/$/,'');
const origin=new URL(base);
if(origin.protocol!=='http:'||!['127.0.0.1','localhost','[::1]'].includes(origin.hostname))throw Error('A loopback test URL is required.');
const out=path.resolve(process.env.EYES_TEST_OUT||path.join(root,'experiments/spoken_keyboard_20261203'));
fs.mkdirSync(out,{recursive:true});
const checks=[],audits=[],errors=[],externalRequests=[],unexpectedRequests=[],contexts=[];
const password='UI_only_password_20261203!';
const candidates=[
 {id:'ui_nacho_cheese',name:'도도한 나쵸 치즈맛',quantity:'92g',manufacturer:'시험 제조사'},
 {id:'ui_nacho_other',name:'시험용 다른 맛 나쵸',quantity:'100g',manufacturer:'시험 제조사'}
];
const pending={analysis_id:'ui_keyboard_candidate',source_mode:'capture_request',priority:'unknown',product_name:null,
 images:[{image_id:'ui_frame',size:[640,480]}],evidence:[],allergen_results:[{allergen:'우유',decision:'UNKNOWN'}],
 front_candidates:candidates,needs_additional_image:true,requested_region:'제품명·맛·용량',
 catalog_lookup:{status:'identity_incomplete'},speech:'상품 후보가 있어요. 맛과 용량을 확인해 주세요.'};
const confirmed={analysis_id:'ui_keyboard_confirmed',source_mode:'catalog',priority:'contains',product_name:'도도한 나쵸 치즈맛',net_quantity:'92g',
 images:[{image_id:'ui_frame',size:[640,480]}],evidence:[],front_candidates:[],
 allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'밀',decision:'CONTAINS'},{allergen:'땅콩',decision:'UNKNOWN'}],
 needs_additional_image:true,requested_region:'같은 상품의 원재료·알레르기 표시',catalog_lookup:{status:'matched'},
 source_scope_note:'분리된 UI 시험값이며 실제 상품 판정이 아니에요.',
 speech:'시험용 상품 DB에서 도도한 나쵸 치즈맛, 92그램을 찾았어요. 등록하신 우유와 밀의 함유 표시가 있어요. 땅콩 관련 정보는 확인이 어려우니 주의해 주세요. 같은 상품의 뒷면 원재료·알레르기 표시를 가까이 비춰 주세요.'};
let browser;

async function activeId(page){return page.evaluate(()=>document.activeElement?.id||'');}
async function tabTo(page,id,limit=70){
 for(let i=0;i<limit;i++){
  if(await activeId(page)===id)return;
  await page.keyboard.press('Tab');
 }
 throw Error('Keyboard could not reach #'+id+'; current focus: '+await activeId(page));
}
async function pressButton(page,id){await tabTo(page,id);await page.keyboard.press('Enter');}
async function fit(page,name){
 const value=await page.evaluate(()=>({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,innerWidth,innerHeight,
  dialogs:[...document.querySelectorAll('dialog[open]')].map(d=>({id:d.id,top:d.getBoundingClientRect().top,bottom:d.getBoundingClientRect().bottom,scroll:d.scrollHeight,client:d.clientHeight}))}));
 assert(value.width<=value.innerWidth&&value.height<=value.innerHeight,name+' viewport scroll: '+JSON.stringify(value));
 for(const d of value.dialogs)assert(d.top>=-1&&d.bottom<=value.innerHeight+1&&d.scroll<=d.client+1,name+' dialog clipped: '+JSON.stringify(d));
}
async function audit(page,name){
 if(!await page.evaluate(()=>Boolean(window.axe)))await page.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});
 const result=await page.evaluate(()=>axe.run());
 const issues=result.violations.map(x=>({id:x.id,targets:x.nodes.map(n=>n.target)}));
 audits.push({name,violations:issues});assert.deepEqual(issues,[],name+' axe violations');
}

async function fixture(mode,login){
 const context=await browser.newContext({viewport:{width:1440,height:810}});
 contexts.push(context);
 const page=await context.newPage(),spoken=[];
 let user=null,photos=0,confirmedCount=0,cameraChecks=0;
 await page.exposeFunction('__recordKeyboardSpeech',entry=>spoken.push(entry));
 await page.addInitScript(()=>{
  window.__speechObjects=[];window.__mediaCalls=[];window.__recognitionStarts=0;window.__cancelCount=0;window.__stoppedTracks=0;
  window.__holdIntro=false;window.__holdAll=false;window.__denyCamera=false;window.__lastSpeechRequest=null;
  window.addEventListener('eyes-speech-requested',e=>window.__lastSpeechRequest={...e.detail});
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{
   getVoices:()=>[{name:'Isolated Korean test voice',lang:'ko-KR',localService:true}],addEventListener(){},removeEventListener(){},resume(){},
   cancel(){window.__cancelCount++;},
   speak(u){
    const request=window.__lastSpeechRequest;
    const entry={u,text:u.text,purpose:request?.purpose||'welcome',requestId:request?.requestId??null};
    window.__speechObjects.push(entry);window.__recordKeyboardSpeech({text:entry.text,purpose:entry.purpose,requestId:entry.requestId});u.onstart?.();
    if(!window.__holdAll&&!(window.__holdIntro&&entry.purpose==='camera-intro'))setTimeout(()=>u.onend?.(),20);
   }
  }});
  const fakeRecognition=class{constructor(){} start(){window.__recognitionStarts++;throw new Error('Microphone use is forbidden in this keyboard test.');}abort(){}stop(){}};
  window.SpeechRecognition=fakeRecognition;window.webkitSpeechRecognition=fakeRecognition;
  const fakeMedia=async constraints=>{
   window.__mediaCalls.push(constraints);
   if(constraints?.audio)throw new Error('Audio capture is forbidden in this keyboard test.');
   if(window.__denyCamera)throw new DOMException('Isolated permission-denied fixture','NotAllowedError');
   const c=document.createElement('canvas');c.width=640;c.height=480;const x=c.getContext('2d');
   x.fillStyle='white';x.fillRect(0,0,640,480);x.fillStyle='#222';x.fillRect(100,80,440,320);x.fillStyle='white';x.font='32px sans-serif';x.fillText('VIRTUAL UI FRAME',120,220);
   const stream=c.captureStream(10);for(const track of stream.getTracks()){const stop=track.stop.bind(track);track.stop=()=>{window.__stoppedTracks++;stop();};}return stream;
  };
  if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{}});
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:fakeMedia});
  Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{configurable:true,value:async()=>[{kind:'videoinput',deviceId:'ui_virtual',label:'가상 시험 카메라'}]});
 });
 page.on('pageerror',error=>errors.push(error.message));
 await context.route('**/*',route=>{
  const request=route.request(),url=new URL(request.url());
  if(!['http:','https:'].includes(url.protocol))return route.continue();
  if(url.origin!==origin.origin){externalRequests.push(url.origin+url.pathname);return route.abort();}
  if(!url.pathname.startsWith('/api/'))return route.continue();
  const body=()=>request.postDataJSON();
  if(url.pathname==='/api/account/me')return route.fulfill({json:{user}});
  if(url.pathname==='/api/account/login'){
   assert.equal(body().username,'ui_only');assert.equal(body().password,password);
   user={id:'ui_only_member',username:'ui_only',display_name:'키보드 시험',preferences:{allergens:[],avoid_ingredients:[],profile_configured:false,auto_voice:mode==='screen'}};
   return route.fulfill({json:{user}});
  }
  if(url.pathname==='/api/account/logout'){user=null;return route.fulfill({json:{ok:true}});}
  if(url.pathname==='/api/account/profile'){const value=body();user={...user,display_name:value.display_name,preferences:value.preferences};return route.fulfill({json:{user}});}
  if(url.pathname==='/api/guest/end')return route.fulfill({json:{ok:true}});
  if(url.pathname==='/api/camera-check'){cameraChecks++;return route.fulfill({json:{code:'ready',ready:true,message:'가상 시험에서 글자가 읽혀요.'}});}
  if(url.pathname==='/api/analyze'){
   photos++;const raw=request.postDataBuffer().toString('utf8');for(const material of ['우유','땅콩','밀'])assert(raw.includes(material));
   return route.fulfill({json:pending});
  }
  if(url.pathname==='/api/confirm-product'){confirmedCount++;assert.equal(body().product_id,candidates[0].id);return route.fulfill({json:confirmed});}
  if(url.pathname==='/api/rephrase')return route.fulfill({json:confirmed});
  if(request.method()==='GET'&&!url.pathname.startsWith('/api/account/'))return route.continue();
  unexpectedRequests.push(request.method()+' '+url.pathname);return route.fulfill({status:400,json:{detail:'Unexpected request blocked by keyboard fixture.'}});
 });
 return {context,page,spoken,mode,login,get photos(){return photos;},get confirmedCount(){return confirmedCount;},get cameraChecks(){return cameraChecks;}};
}

async function journey(mode,login,introGuard=false){
 const f=await fixture(mode,login),{page,spoken}=f,name=mode+'-'+(login?'login':'guest');
 await page.goto(base);await page.locator('#entry-mode').waitFor();
 await page.waitForFunction(()=>document.activeElement?.id==='entry-mode-voice');
 await fit(page,name+'-entry');
 if(mode==='screen')await tabTo(page,'entry-mode-screen');
 await page.keyboard.press('Enter');await page.locator('#entry-choice').waitFor();
 if(login){
  await pressButton(page,'entry-login');await page.locator('#entry-auth').waitFor();assert.equal(await activeId(page),'entry-username');
  await page.keyboard.type('ui_only');await page.keyboard.press('Tab');assert.equal(await activeId(page),'entry-password');
  await page.keyboard.type(password);await page.keyboard.press('Enter');
 }else await pressButton(page,'entry-guest');
 await page.waitForURL('**/shop*');await page.locator('#profile-dialog').waitFor();
 await page.waitForFunction(()=>window.EyesAccount?.ready&&window.EyesCameraQuality);
 await page.evaluate(()=>{EyesCameraQuality.measure=()=>({ready:true,gray:new Uint8Array(192*144),code:'steady',message:'가상 시험 프레임'});});
 assert.equal(await page.evaluate(()=>EyesAccess.mode),mode);
 for(const id of ['allergen-0','allergen-1','allergen-2']){await tabTo(page,id);await page.keyboard.press('Space');}
 assert.deepEqual(await page.evaluate(()=>EyesApp.profile().allergens),['우유','땅콩','밀']);
 if(mode==='voice'){
  await page.keyboard.press('Alt+Shift+H');await page.waitForTimeout(80);
  assert(spoken.some(s=>s.text.includes('우유, 땅콩, 밀')&&s.text.includes('컨트롤')),'Profile overview must read selection and shortcut.');
 }
 await audit(page,name+'-profile');await fit(page,name+'-profile');
 if(introGuard)await page.evaluate(()=>window.__holdIntro=true);
 await page.keyboard.press('Control+Enter');await page.locator('#camera-dialog').waitFor();
 await page.waitForFunction(()=>!document.getElementById('camera-capture').disabled);
 if(introGuard){
  await page.waitForFunction(()=>window.__speechObjects.some(x=>x.purpose==='camera-intro'));
  const intro=await page.evaluate(()=>{const x=window.__speechObjects.filter(x=>x.purpose==='camera-intro').at(-1);return {requestId:x.requestId,text:x.text,cancels:window.__cancelCount};});
  await page.keyboard.press('Tab');await page.waitForTimeout(160);
  assert.equal(await page.evaluate(()=>EyesApp.speechPurpose),'camera-intro','Tab focus must not replace camera introduction.');
  assert.equal(await page.evaluate(()=>window.__cancelCount),intro.cancels,'Tab focus cancelled camera introduction.');
  await page.evaluate(requestId=>window.dispatchEvent(new CustomEvent('eyes-speech-state',{detail:{state:'ended',purpose:'camera-intro',requestId:requestId+10000}})),intro.requestId);
  for(let n=0;n<80&&!f.cameraChecks;n++)await page.waitForTimeout(100);
  assert(f.cameraChecks>0,'Virtual frame check did not run.');await page.waitForTimeout(900);assert.equal(f.photos,0,'Unrelated speech ended released auto capture.');
  await page.evaluate(()=>{window.__holdAll=true;const x=window.__speechObjects.filter(x=>x.purpose==='camera-intro').at(-1);x.u.onend?.();});
  await page.evaluate(()=>EyesApp.speakText('자동 촬영 대기 확인을 위한 가상 안내입니다.',{purpose:'guide'}));
  await page.waitForTimeout(1600);assert.equal(f.photos,0,'Auto capture ran while another utterance was speaking.');
  await page.evaluate(()=>{window.__holdAll=false;window.__holdIntro=false;window.__speechObjects.at(-1).u.onend?.();});
  checks.push('camera introduction survives Tab; unrelated speech completion cannot unlock capture; automatic capture waits for all speech');
 }else await page.keyboard.press('Control+Enter');
 await page.locator('#front-candidates-dialog').waitFor({timeout:20000});
 assert.equal(f.photos,1);assert.equal(f.confirmedCount,0);
 await audit(page,name+'-candidates');await fit(page,name+'-candidates');
 assert.equal(await page.evaluate(()=>document.activeElement?.closest('#front-candidates-list')!==null),true);
 await page.keyboard.press('ArrowDown');await page.waitForTimeout(100);
 assert((await page.evaluate(()=>document.activeElement?.innerText||'')).includes(candidates[1].name));
 await page.keyboard.press('End');assert.equal(await activeId(page),'front-candidates-none');
 await page.keyboard.press('Home');assert((await page.evaluate(()=>document.activeElement?.innerText||'')).includes(candidates[0].name));
 await page.keyboard.press('1');await page.waitForFunction(()=>!EyesApp.working&&EyesApp.latest?.analysis_id==='ui_keyboard_confirmed');
 assert.equal(f.confirmedCount,1);await page.waitForTimeout(160);
 if(mode==='screen')assert.equal(spoken.length,0,'Screen mode generated unsolicited speech.');
 else assert(spoken.some(s=>s.text.includes('우유')&&s.text.includes('함유')),'Result caution was not spoken.');
 await page.keyboard.press('Alt+Shift+H');await page.waitForTimeout(80);
 assert(spoken.at(-1).text.includes('우유')&&spoken.at(-1).text.includes('결과'),'Current result help missing.');
 await page.keyboard.press('Alt+Shift+R');await page.waitForTimeout(80);assert(spoken.at(-1).text.includes('우유'));
 await page.evaluate(()=>window.__holdAll=true);await page.keyboard.press('Alt+Shift+R');await page.waitForTimeout(50);
 assert.equal(await page.evaluate(()=>EyesApp.voiceState),'speaking');await page.keyboard.press('Alt+Shift+S');
 assert.equal(await page.evaluate(()=>EyesApp.voiceState),'stopped');await page.evaluate(()=>window.__holdAll=false);
 await audit(page,name+'-result');await fit(page,name+'-result');
 await page.setViewportSize({width:320,height:667});await fit(page,name+'-result-mobile');await audit(page,name+'-result-mobile');await page.setViewportSize({width:1440,height:810});
 await page.evaluate(()=>window.__denyCamera=true);await pressButton(page,'additional-camera');await page.locator('#camera-dialog').waitFor();
 await page.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('권한'));
 await page.waitForFunction(()=>!document.getElementById('camera-retry').hidden&&!document.getElementById('camera-retry').disabled);
 assert(await page.locator('#camera-capture').isDisabled());
 await tabTo(page,'camera-retry');await page.evaluate(()=>window.__denyCamera=false);await page.keyboard.press('Enter');
 await page.waitForFunction(()=>!document.getElementById('camera-capture').disabled);await page.keyboard.press('Escape');
 await page.waitForFunction(()=>!document.getElementById('camera-dialog').open);
 assert.equal(await page.evaluate(()=>window.__recognitionStarts),0);
 assert(await page.evaluate(()=>window.__mediaCalls.every(x=>x.audio===false)));
 assert(await page.evaluate(()=>window.__stoppedTracks>0));
 assert(!spoken.some(s=>s.text.includes(password)),'Password was included in spoken text.');
 checks.push(name+': keyboard-only entry, three allergy selections, save/capture, candidate navigation/number confirmation, result help/repeat/stop, permission-error retry and Escape recovery');
 await page.screenshot({path:path.join(out,name+'-result.png')});await contextClose(f.context);
}

async function contextClose(context){await context.close();const index=contexts.indexOf(context);if(index>=0)contexts.splice(index,1);}

(async()=>{
 const before=await(await fetch(base+'/api/health')).json();let passed=false,failure;
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});
  await journey('voice',false,true);await journey('voice',true,false);await journey('screen',false,false);
  assert.deepEqual(externalRequests,[]);assert.deepEqual(unexpectedRequests,[]);assert.deepEqual(errors,[]);
  const after=await(await fetch(base+'/api/health')).json();assert.equal(after.budget.generation_attempts,before.budget.generation_attempts);
  passed=true;
 }catch(error){failure=error.stack;throw error;}
 finally{
  for(const context of [...contexts])await context.close().catch(()=>{});await browser?.close();
  const report={passed,base,checks,audits,page_errors:errors,blocked_external_requests:externalRequests,unexpected_requests:unexpectedRequests,
   new_model_api_calls:0,real_camera_microphone_or_login_used:false,failure,
   scope:'All user journey inputs use keyboard presses/typing only. DOM evaluation is limited to assertions and synthetic TTS/camera fixture control. Account/product APIs, audio output, webcam and speech recognition are isolated; no physical, real-listening, screen-reader or blind-user validation.'};
  fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify(report,null,2)+'\n');
 }
 console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length,new_model_api_calls:0}));
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
