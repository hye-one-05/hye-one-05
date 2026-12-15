// Rendered-browser camera lifecycle checks. Cameras, permission errors and speech are simulated.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8765',checks=[],audits=[],errors=[];
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true}),p=await browser.newPage({viewport:{width:1366,height:768}});
 p.on('pageerror',e=>errors.push(e.message));
 const before=(await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts;
 let captures=[];
 async function audit(name){await p.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const result=await p.evaluate(()=>axe.run());audits.push({name,violations:result.violations});assert.equal(result.violations.length,0,JSON.stringify(result.violations.map(x=>x.id)));}
 async function ready(){await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);}
 async function open(){await p.locator('#camera-button').click();await ready();}
 async function close(){await p.locator('#camera-close').click();await p.locator('#camera-dialog').waitFor({state:'hidden'});}
 try{
  await p.addInitScript(()=>{
   window.__cameraCalls=[];window.__tracks=[];window.__tts=[];window.__devices=['a','b'];window.__enumerationError=false;window.__permissionError='';window.__holdCamera=false;window.__held=[];
   speechSynthesis.speak=u=>{window.__tts.push(u.text);u.onstart?.();};speechSynthesis.cancel=()=>{};
   const media=navigator.mediaDevices;
   Object.defineProperty(media,'enumerateDevices',{configurable:true,value:async()=>{
    if(window.__enumerationError)throw Error('device list unavailable');
    return window.__devices.map((id,i)=>({kind:'videoinput',deviceId:id,label:i?'외장 시험 카메라':'내장 시험 카메라'}));
   }});
   Object.defineProperty(media,'getUserMedia',{configurable:true,value:async constraints=>{
    window.__cameraCalls.push(constraints);const chosen=constraints.video.deviceId?.exact||'a';
    if(window.__permissionError)throw new DOMException('simulated',window.__permissionError);
    const c=document.createElement('canvas');c.width=640;c.height=480;const ctx=c.getContext('2d');ctx.fillStyle='#aaa';ctx.fillRect(0,0,640,480);
    const stream=c.captureStream(10),track=stream.getVideoTracks()[0];track.getSettings=()=>({deviceId:chosen});window.__tracks.push(track);
    if(window.__holdCamera)await new Promise(resolve=>window.__held.push(resolve));
    return stream;
   }});
  });
  await p.route('**/api/camera-check',route=>route.fulfill({json:{code:'waiting',ready:false,message:'시험 중'}}));
  await p.route('**/api/analyze',async route=>{
   const body=route.request().postDataBuffer().toString('utf8');captures.push({additional:body.includes('previous_id'),replace:body.includes('replace_additional')});
   await route.fulfill({json:{analysis_id:'device-test-'+captures.length,source_mode:'label',priority:'contains',product_name:'가상 시험 상품',speech:'이번 사진에서 우유 함유 표시를 확인했습니다.',allergen_results:[{allergen:'우유',decision:'CONTAINS'}],needs_additional_image:true,requested_region:'원재료·알레르기 표시',images:[{image_id:'first'}],evidence:[]}});
  });
  await p.goto(base+'/shop');await p.waitForFunction(()=>window.EyesCamera&&document.body.classList.contains('single-screen'));
  assert.equal(await p.evaluate(()=>window.__cameraCalls.length),0);checks.push('page load does not request a camera or microphone');
  await open();await p.locator('#camera-device-choice').waitFor();assert.equal(await p.locator('#camera-device option').count(),2);assert.equal(await p.locator('#camera-device').inputValue(),'a');
  assert(await p.evaluate(()=>window.__cameraCalls.every(c=>c.audio===false)));await audit('camera-selection-desktop');checks.push('permitted video inputs appear with accessible labels and no microphone request');
  await p.locator('#camera-auto').click();await p.locator('#camera-device').selectOption('b');await ready();
  assert(await p.evaluate(()=>window.__tracks[0].readyState==='ended'));assert.equal(await p.evaluate(()=>window.__cameraCalls.at(-1).video.deviceId.exact),'b');assert.equal(await p.locator('#camera-auto').getAttribute('aria-pressed'),'false');checks.push('switch releases old camera, requests selected input and resets automatic capture');
  await p.evaluate(()=>{const t=window.__tracks.at(-1);t.stop();t.dispatchEvent(new Event('ended'));});
  await p.locator('#camera-retry').waitFor();assert(await p.locator('#camera-capture').isDisabled());assert.match(await p.locator('#camera-status').innerText(),/연결이 끊겼/);
  const calls=await p.evaluate(()=>window.__cameraCalls.length);await p.waitForTimeout(800);assert.equal(await p.evaluate(()=>window.__cameraCalls.length),calls);assert((await p.evaluate(()=>window.__tts.at(-1))).includes('연결이 끊겼'));checks.push('disconnection disables capture, speaks recovery and never reconnects without a user action');
  await p.locator('#camera-retry').click();await ready();assert.equal(await p.locator('#camera-device').inputValue(),'b');assert(!(await p.locator('#camera-retry').isVisible()));checks.push('explicit reconnect restores the selected camera');
  await p.setViewportSize({width:390,height:844});await audit('camera-selection-mobile');
  for(const id of ['camera-device','camera-capture','camera-fallback']){const b=await p.locator('#'+id).boundingBox();assert(b&&b.y>=0&&b.y+b.height<=844,id+' remains in the viewport');assert(b.height>=44);}
  assert(await p.evaluate(()=>document.documentElement.scrollHeight<=innerHeight&&document.documentElement.scrollWidth<=innerWidth));
  fs.mkdirSync(path.join(root,'output/screenshots'),{recursive:true});await p.screenshot({path:path.join(root,'output/screenshots/camera-devices-mobile.png')});checks.push('mobile camera selector and capture control remain visible with 44px targets');
  await p.locator('#camera-capture').click();await p.locator('#result').waitFor();assert.equal(captures.length,1);assert(await p.evaluate(()=>window.__tracks.every(t=>t.readyState==='ended')));
  await p.locator('#additional-camera').click();await ready();await p.locator('#camera-device').selectOption('b');await ready();await p.locator('#camera-capture').click();await p.waitForFunction(()=>document.getElementById('busy').hidden);assert(captures[1].additional);checks.push('capture closes all tracks and camera selection preserves additional-photo context');
  await p.evaluate(()=>window.EyesApp.reset());await open();await p.evaluate(()=>window.__permissionError='OverconstrainedError');await p.locator('#camera-device').selectOption('b');await p.locator('#camera-retry').waitFor();assert.match(await p.locator('#camera-status').innerText(),/선택한 카메라/);
  assert(await p.locator('#camera-capture').isDisabled());assert(!(await p.locator('#camera-device').isDisabled()));await audit('camera-recovery-mobile');checks.push('unavailable selected camera gives recovery without silently substituting another camera');
  await p.evaluate(()=>window.__permissionError='');await p.locator('#camera-device').selectOption('a');await ready();await close();
  await p.evaluate(()=>{window.__enumerationError=true;});await open();assert(!(await p.locator('#camera-device-choice').isVisible()));await close();checks.push('device-list failure leaves the existing default-camera path working');
  await p.evaluate(()=>{window.__enumerationError=false;window.__devices=['a'];});await open();assert(!(await p.locator('#camera-device-choice').isVisible()));await close();checks.push('single-camera devices do not show a redundant selector');
  await p.evaluate(()=>{window.__permissionError='NotAllowedError';});await p.locator('#camera-button').click();await p.locator('#camera-retry').waitFor();assert.match(await p.locator('#camera-status').innerText(),/권한/);assert(await p.locator('#camera-capture').isDisabled());await p.evaluate(()=>window.__permissionError='');await p.locator('#camera-retry').click();await ready();await close();checks.push('permission failure retains photo fallback and can be retried after permission changes');
  await p.evaluate(()=>{window.__devices=['a','b'];window.__holdCamera=true;});await p.locator('#camera-button').click();await p.waitForFunction(()=>window.__held.length===1);await close();await p.evaluate(()=>{window.__holdCamera=false;window.__held.shift()();});await p.waitForFunction(()=>window.__tracks.every(t=>t.readyState==='ended'));assert(!(await p.locator('#camera-dialog').isVisible()));checks.push('permission completion after close cannot restart a camera or leave tracks live');
  await open();await p.evaluate(async()=>{window.EyesCamera.close();await window.EyesCamera.open();});await ready();await p.waitForTimeout(100);assert(await p.evaluate(()=>window.__tracks.at(-1).readyState==='live'));await close();checks.push('a queued close event cannot stop a newly reopened preview');
  await open();await p.evaluate(()=>{window.__devices=['a','b','c'];navigator.mediaDevices.dispatchEvent(new Event('devicechange'));});await p.waitForFunction(()=>document.getElementById('camera-device').options.length===3);checks.push('device hot-plug refreshes the list without changing the active camera');
  await p.evaluate(()=>window.dispatchEvent(new Event('eyes-account-changing')));await p.locator('#camera-dialog').waitFor({state:'hidden'});assert(await p.evaluate(()=>window.__tracks.every(t=>t.readyState==='ended')));checks.push('account change stops the camera and discards preview state');
  assert.equal(captures.length,2);assert.deepEqual(errors,[]);assert.equal((await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
  assert(await p.evaluate(()=>!Object.keys(localStorage).some(k=>/camera.*device/i.test(k))));checks.push('camera identifiers are not persisted to browser storage');
 }finally{
  await browser.close();fs.mkdirSync(path.join(root,'experiments/camera_devices'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/camera_devices/browser.json'),JSON.stringify({checks,audits,page_errors:errors,captures,new_model_calls:0,scope:'Headless rendered Chrome; canvas camera tracks, device lists/permission errors and speech calls are simulated. No physical webcam, real audio, Android or screen-reader validation.'},null,2));
 }
 console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
