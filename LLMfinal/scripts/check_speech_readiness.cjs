// Rendered browser checks with simulated speech/virtual camera only.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8765',checks=[],audits=[],errors=[];
(async()=>{const browser=await chromium.launch({channel:'chrome',headless:true}),p=await browser.newPage({viewport:{width:1366,height:768}});p.on('pageerror',e=>errors.push(e.message));
 const before=(await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts;let analysisRequests=0;
 try{
  await p.addInitScript(()=>{
   window.__spoken=[];window.__voices=[];window.__voiceListeners=new Set();window.__speechMode='start';window.__cancelFails=false;window.__listFails=false;window.__cancels=0;window.__cameraCalls=0;window.__tracks=[];
   window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
   Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{
    getVoices(){if(window.__listFails)throw Error('unavailable');return window.__voices;},
    addEventListener(type,fn){window.__voiceListeners.add(fn);},removeEventListener(type,fn){window.__voiceListeners.delete(fn);},
    cancel(){window.__cancels++;if(window.__cancelFails)throw Error('cancel unavailable');},pause(){},
    speak(u){window.__spoken.push(u);if(window.__speechMode==='start')u.onstart?.();else if(window.__speechMode==='deny')u.onerror?.({error:'not-allowed'});}
   }});
   window.__loadVoices=()=>{window.__voices=[{name:'Remote Korean',lang:'ko-KR',localService:false,default:true},{name:'Local Korean',lang:'ko-KR',localService:true}];window.__voiceListeners.forEach(fn=>fn());};
   const timeout=window.setTimeout;window.setTimeout=(fn,ms,...args)=>timeout(fn,ms===8000?80:ms,...args);
   Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{window.__cameraCalls++;const canvas=document.createElement('canvas');canvas.width=640;canvas.height=480;const ctx=canvas.getContext('2d');ctx.fillStyle='#ddd';ctx.fillRect(0,0,640,480);const stream=canvas.captureStream(10);window.__tracks.push(...stream.getTracks());return stream;}});
  });
  await p.route('**/api/analyze**',async route=>{analysisRequests++;await route.abort();});
  await p.route('**/api/camera-check',async route=>{analysisRequests++;await route.abort();});
  async function audit(name){await p.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const r=await p.evaluate(()=>axe.run());audits.push({name,violations:r.violations});assert.equal(r.violations.length,0,JSON.stringify(r.violations.map(v=>v.id)));}
  async function guide(){await p.locator('.sidebar-nav .guide-trigger').click();await p.locator('#guide-dialog').waitFor({state:'visible'});}
  await p.goto(base+'/shop');await p.waitForFunction(()=>document.body.classList.contains('single-screen'));await guide();
  assert.match(await p.locator('#device-voice-status').innerText(),/아직 목록에 없어요/);assert.equal(await p.evaluate(()=>window.__cameraCalls),0);await audit('guide-before-voices');checks.push('guide checks capabilities without opening camera or microphone');
  await p.locator('#voice-test').click();assert.equal(await p.evaluate(()=>window.__spoken.length),0);await p.evaluate(()=>window.__loadVoices());await p.waitForFunction(()=>window.__spoken.length===1);
  assert.equal(await p.evaluate(()=>window.__spoken[0].voice.name),'Local Korean');assert.match(await p.locator('#speech-check-status').innerText(),/재생하고/);checks.push('delayed Korean voice becomes available and local voice is selected');
  await p.locator('#voice-test-stop').click();assert.match(await p.locator('#speech-check-status').innerText(),/중지/);checks.push('test audio has a direct stop control');
  await p.evaluate(()=>{window.__voices=[];});const count=await p.evaluate(()=>window.__spoken.length);await p.locator('#voice-test').click();await p.locator('#voice-test-stop').click();await p.evaluate(()=>window.__loadVoices());assert.equal(await p.evaluate(()=>window.__spoken.length),count);checks.push('stopping while voices load prevents late playback');
  await p.evaluate(()=>window.__speechMode='deny');await p.locator('#voice-test').click();assert.match(await p.locator('#speech-check-status').innerText(),/직접 눌러/);checks.push('autoplay refusal gives a visible action instead of silent failure');
  await p.evaluate(()=>window.__speechMode='no-start');await p.locator('#voice-test').click();await p.waitForFunction(()=>document.getElementById('speech-check-status').textContent.includes('시작을 확인하지'));checks.push('missing playback-start signal has a bounded recovery message');
  await p.evaluate(()=>window.__listFails=true);await p.locator('#voice-test').click();assert.match(await p.locator('#speech-check-status').innerText(),/목록을 읽지 못/);await p.evaluate(()=>window.__listFails=false);checks.push('voice-list failure stays inside the audio feature');
  await p.evaluate(()=>{window.__voices=[];window.__speechMode='start';});await p.locator('#voice-test').click();await p.evaluate(()=>window.dispatchEvent(new Event('eyes-account-changing')));await p.locator('#guide-dialog').waitFor({state:'hidden'});const stopped=await p.evaluate(()=>window.__spoken.length);await p.evaluate(()=>window.__loadVoices());assert.equal(await p.evaluate(()=>window.__spoken.length),stopped);checks.push('account-change event cancels queued speech and closes helper');
  await p.setViewportSize({width:390,height:844});await guide();assert.match(await p.locator('#speech-check-status').innerText(),/분석 없이/);await audit('voice-helper-mobile');for(const id of ['voice-test','voice-test-stop']){const box=await p.locator('#'+id).boundingBox();assert(box&&box.y>=0&&box.y+box.height<=844);}
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight));fs.mkdirSync(path.join(root,'output/screenshots'),{recursive:true});await p.screenshot({path:path.join(root,'output/screenshots/speech-helper-mobile.png')});await p.keyboard.press('Escape');checks.push('mobile helper keeps both audio controls visible and preserves one-screen page');
  await p.evaluate(()=>window.__cancelFails=true);await p.locator('#camera-button').click();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);assert(await p.locator('#camera-voice-status').isVisible());const capture=await p.locator('#camera-capture').boundingBox();assert(capture&&capture.y>=0&&capture.y+capture.height<=844);await audit('mobile-camera-with-speech-error');await p.screenshot({path:path.join(root,'output/screenshots/camera-speech-error-mobile.png')});await p.locator('#camera-close').click();assert(await p.evaluate(()=>window.__tracks.length>0&&window.__tracks.every(t=>t.readyState==='ended')));checks.push('speech cancel failure keeps mobile capture visible and cannot keep virtual camera tracks running');
  await p.evaluate(()=>{window.__cancelFails=false;window.SpeechSynthesisUtterance=undefined;Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:undefined,configurable:true});});await guide();assert.match(await p.locator('#device-camera-status').innerText(),/사진 선택/);assert.match(await p.locator('#device-voice-status').innerText(),/지원하지/);checks.push('unsupported camera and speech retain photo/text fallback');
  assert.deepEqual(errors,[]);assert.equal(analysisRequests,0);assert.equal((await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
 }finally{await browser.close();fs.mkdirSync(path.join(root,'experiments/speech_readiness'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/speech_readiness/browser.json'),JSON.stringify({checks,audits,page_errors:errors,analysis_requests:analysisRequests,new_model_calls:0,scope:'Rendered browser, simulated voices/utterance lifecycle, accelerated start timeout and canvas camera. No physical camera, actual audio hearing, microphone, or independent assistive-technology validation.'},null,2));}
 console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
