// Virtual frames and simulated TTS verify sequencing, not physical-camera quality.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const rt='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies';
const {chromium}=require(rt+'/node/node_modules/playwright'),base='http://127.0.0.1:8783';
(async()=>{const before=await(await fetch(base+'/api/health')).json(),browser=await chromium.launch({channel:'chrome',headless:true});let frameChecks=0,photos=0;
 try{
  const p=await browser.newPage({viewport:{width:1440,height:810}});
  await p.addInitScript(()=>{
   sessionStorage.setItem('eyes-access-mode','voice');window.__spoken=[];window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
   speechSynthesis.getVoices=()=>[{name:'UI Korean',lang:'ko-KR',localService:true}];speechSynthesis.speak=u=>{window.__spoken.push(u);u.onstart?.();};speechSynthesis.cancel=()=>{};
   Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{const c=document.createElement('canvas');c.width=640;c.height=480;const x=c.getContext('2d');let n=0;setInterval(()=>{x.fillStyle='white';x.fillRect(0,0,640,480);x.fillStyle='black';x.fillText('UI virtual frame '+n++,100,100);},80);return c.captureStream(10);}});
  });
  await p.route('**/api/**',r=>{
   const u=new URL(r.request().url());
   if(u.pathname==='/api/camera-check'){frameChecks++;return r.fulfill({json:{code:'ready',ready:true,message:'시험용 글자 확인'}});}
   if(u.pathname==='/api/analyze'){photos++;return r.fulfill({json:{analysis_id:'ui-virtual-photo',priority:'unknown',source_mode:'capture_request',images:[],evidence:[],front_candidates:[],allergen_results:[],needs_additional_image:true,speech:'시험용 촬영 완료'}});}
   if(r.request().method()!=='GET')return r.fulfill({json:{ok:true}});
   return r.continue();
  });
  await p.goto(base+'/shop');await p.waitForFunction(()=>EyesAccount.ready&&EyesCameraQuality);
  await p.evaluate(()=>{EyesCameraQuality.measure=()=>({ready:true,gray:new Uint8Array(192*144),code:'steady',message:'UI 시험 프레임'});EyesCamera.open({auto:true});});
  await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);for(let i=0;i<60&&frameChecks===0;i++)await p.waitForTimeout(100);assert(frameChecks>0);await p.waitForTimeout(1600);
  assert.equal(photos,0);assert(await p.locator('#camera-dialog').isVisible());assert((await p.evaluate(()=>window.__spoken.at(-1).text)).includes('촬영하고 확인'));
  await p.evaluate(()=>window.__spoken.at(-1).onend());await p.waitForFunction(()=>EyesApp.latest?.analysis_id==='ui-virtual-photo');assert.equal(photos,1);assert(await p.locator('#camera-dialog').isHidden());
  const after=await(await fetch(base+'/api/health')).json();assert.equal(after.budget.generation_attempts,before.budget.generation_attempts);
  const out=path.resolve(__dirname,'../experiments/access_modes/camera_intro.json');fs.writeFileSync(out,JSON.stringify({passed:true,checks:['ready virtual frames do not auto-capture while the introductory button guide is speaking','one automatic capture follows the guide end and closes the camera'],new_api_calls:0,scope:'Virtual canvas, simulated quality/label readiness and speech lifecycle; no physical camera or recognition accuracy claim.'},null,2));console.log(JSON.stringify({passed:true,checks:2,new_api_calls:0}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
