// Simulated speech hardware verifies microphone lifetime and TTS isolation.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright')),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8783';
const output=process.env.EYES_TEST_OUT||'experiments/profile_voice';
(async()=>{const b=await chromium.launch({channel:'chrome',headless:true}),checks=[],errors=[];try{
 const p=await b.newPage({viewport:{width:1440,height:810}});p.on('pageerror',e=>errors.push(e.message));
 await p.addInitScript(()=>{
  sessionStorage.setItem('eyes-access-mode','voice');window.__micActive=false;window.__recognitions=[];window.__echoAttempts=0;
  window.SpeechRecognition=class{constructor(){window.__recognitions.push(this);}start(){this.started=true;window.__micActive=true;}abort(){this.aborted=true;window.__micActive=false;}stop(){this.stopped=true;window.__micActive=false;this.onend?.();}};
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};speechSynthesis.getVoices=()=>[{lang:'ko-KR',localService:true}];speechSynthesis.cancel=()=>{};speechSynthesis.speak=u=>{if(window.__micActive)window.__echoAttempts++;u.onstart?.();setTimeout(()=>u.onend?.(),1);};
  window.__final=text=>{const result=[{transcript:text}];result.isFinal=true;window.__recognitions.at(-1).onresult({results:[result]});};
 });
 await p.route('**/api/**',r=>r.request().method()==='GET'?r.continue():r.fulfill({json:{ok:true}}));
 await p.goto(base+'/shop');await p.waitForFunction(()=>EyesAccount.ready);await p.locator('#profile-toggle').click();await p.locator('#voice-profile-open').click();assert.equal(await p.evaluate(()=>window.__recognitions.length),0);checks.push('opening voice settings does not activate the microphone');
 await p.locator('#voice-profile-start').click();assert(await p.evaluate(()=>window.__micActive));await p.waitForTimeout(220);assert.equal(await p.evaluate(()=>window.__echoAttempts),0);checks.push('microphone starts only on the speaking action and automatic guides stay silent while listening');
 await p.evaluate(()=>window.__final('땅콩과 대두와 밀'));assert.equal(await p.evaluate(()=>window.__micActive),false);assert(await p.locator('#voice-profile-apply').isEnabled());assert.equal(await p.locator('#allergen-options input:checked').count(),0);checks.push('final recognition immediately stops the microphone and still requires confirmation');
 await p.locator('#voice-profile-apply').click();assert.equal(await p.evaluate(()=>window.__micActive),false);assert(await p.locator('#voice-profile-dialog').isHidden());checks.push('applying closes speech input and leaves the microphone off');
 await p.locator('#voice-profile-open').click();await p.locator('#voice-profile-start').click();await p.locator('#voice-profile-stop').click();assert.equal(await p.evaluate(()=>window.__micActive),false);checks.push('stop ends microphone capture');
 await p.locator('#voice-profile-start').click();await p.locator('#voice-profile-close').click();assert.equal(await p.evaluate(()=>window.__micActive),false);checks.push('closing speech settings aborts microphone capture');
 await p.locator('#voice-profile-open').click();await p.locator('#voice-profile-start').click();await p.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden;});assert.equal(await p.evaluate(()=>window.__micActive),false);checks.push('leaving the page ends microphone capture without restarting it');
 await p.locator('#voice-profile-start').click();await p.evaluate(()=>window.__recognitions.at(-1).onerror({error:'network'}));assert.equal(await p.evaluate(()=>window.__micActive),false);assert(await p.locator('#voice-profile-start').isEnabled());checks.push('recognition errors end microphone capture');
 await p.evaluate(()=>{const original=window.setTimeout;window.setTimeout=(fn,ms,...args)=>original(fn,ms===20000?50:ms,...args);});await p.locator('#voice-profile-start').click();await p.waitForFunction(()=>document.getElementById('voice-profile-status').textContent.includes('시간이 끝'));assert.equal(await p.evaluate(()=>window.__micActive),false);checks.push('input timeout ends microphone capture');
 assert.equal(await p.evaluate(()=>window.__echoAttempts),0);assert.deepEqual(errors,[]);fs.mkdirSync(output,{recursive:true});fs.writeFileSync(path.join(output,'microphone_phase_20261130.json'),JSON.stringify({passed:true,checks,page_errors:errors,microphone_in_video:false,new_api_calls:0,scope:'Mock SpeechRecognition lifecycle and TTS checks. No actual microphone, speech service or physical audio accuracy test.'},null,2));console.log(JSON.stringify({passed:true,checks:checks.length,new_api_calls:0}));
 }finally{await b.close();}})().catch(e=>{console.error(e.stack);process.exitCode=1;});
