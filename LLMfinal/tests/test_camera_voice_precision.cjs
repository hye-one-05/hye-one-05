// Isolated camera framing/speech regression: local files and canvas video only.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const project=path.resolve(__dirname,'..'),base='http://127.0.0.1:48112';
const out=path.join(project,'.local/camera_voice_20261210/browser.json');
const checks=[],errors=[],unexpected=[],measurements=[];
let browser;
async function fixture({mode='voice',mirror=false,before=false}={}){
 const context=await browser.newContext({viewport:{width:1280,height:820}}),page=await context.newPage();
 page.setDefaultTimeout(12000);page.on('pageerror',error=>errors.push(error.message));
 let frames=0,analyses=0;
 await page.addInitScript(mode=>{
  sessionStorage.setItem('eyes-access-mode',mode);window.__cameraTest={speech:[],requests:[],media:[],mic:0};
  window.addEventListener('eyes-speech-requested',e=>__cameraTest.requests.push(e.detail));
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{getVoices:()=>[{name:'Virtual Korean',lang:'ko-KR',localService:true}],addEventListener(){},removeEventListener(){},resume(){},cancel(){},speak(u){const r=__cameraTest.requests.at(-1);__cameraTest.speech.push({text:u.text,purpose:r?.purpose});u.onstart?.();setTimeout(()=>u.onend?.(),10);}}});
  window.SpeechRecognition=class{start(){__cameraTest.mic++;}abort(){}stop(){}};
  if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{}});
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async options=>{
   __cameraTest.media.push(options);if(options.audio)throw Error('Physical audio prohibited');
   const c=document.createElement('canvas');c.width=640;c.height=480;const x=c.getContext('2d');x.fillStyle='white';x.fillRect(0,0,640,480);x.fillStyle='black';x.fillRect(30,30,550,400);return c.captureStream(10);
  }});
  Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{configurable:true,value:async()=>[]});
 },mode);
 await context.route('**/*',route=>{
  const url=new URL(route.request().url()),p=url.pathname;
  if(url.origin!==base){unexpected.push(url.origin+p);return route.abort();}
  if(p==='/api/health')return route.fulfill({json:{privacy_mode:'guest_memory_only_v1',allergens:['우유','밀','땅콩'],external_ai_enabled:false,offline_demo:true}});
  if(p==='/api/account/me')return route.fulfill({json:{user:null}});
  if(p==='/api/samples')return route.fulfill({json:[]});
  if(p==='/api/guest/end')return route.fulfill({json:{ok:true}});
  if(p==='/api/camera-check'){frames++;return route.fulfill({json:{code:'text_edge',ready:false,coordinate_space:'unmirrored_camera_pixels',clipped_edges:['left'],message:'화면 왼쪽의 글자가 걸려 있어요. 상품이 화면 오른쪽으로 이동하도록 맞춰 주세요.'}});}
  if(p==='/api/analyze'){analyses++;return route.fulfill({status:400,json:{detail:'Unexpected synthetic photo analysis'}});}
  if(p.startsWith('/api/')){unexpected.push(p);return route.fulfill({status:400,json:{detail:'Unexpected test route'}});}
  if(p==='/shop')return route.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync(path.join(project,'web/index.html'))});
  if(p.startsWith('/static/')){
   const rel=p.slice(8),folder=before&&['camera.js','access_mode.js'].includes(rel)?'.local/camera_voice_20261210/before/web':'web';
   const file=path.resolve(project,folder,rel);
   if(!file.startsWith(path.resolve(project,folder)+path.sep))throw Error('Invalid local fixture path');
   if(fs.existsSync(file))return route.fulfill({contentType:rel.endsWith('.js')?'application/javascript; charset=utf-8':rel.endsWith('.css')?'text/css; charset=utf-8':'application/octet-stream',body:fs.readFileSync(file)});
  }
  return route.fulfill({status:204,body:''});
 });
 await page.goto(base+'/shop');await page.waitForFunction(()=>window.EyesAccount?.ready&&window.EyesCamera&&window.EyesAccess);await page.waitForTimeout(300);
 await page.evaluate(mirror=>{document.getElementById('camera-video').style.transform=mirror?'scaleX(-1)':'none';EyesCameraQuality.measure=()=>({ready:true,gray:new Uint8Array(192*144)});EyesCamera.open({auto:true});},mirror);
 await page.waitForFunction(()=>!document.getElementById('camera-capture').disabled);
 if(mode==='voice')await page.waitForFunction(()=>__cameraTest.speech.some(x=>x.purpose==='camera-intro'));
 return {page,context,get frames(){return frames;},get analyses(){return analyses;}};
}
(async()=>{
 browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const old=await fixture({before:true});const beforeText=await old.page.evaluate(()=>__cameraTest.speech.filter(x=>x.purpose==='camera-intro').at(-1).text);await old.context.close();
  const current=await fixture();const p=current.page;
  const brief=await p.evaluate(()=>__cameraTest.speech.filter(x=>x.purpose==='camera-intro').at(-1).text);
  assert(brief.length<beforeText.length*.75);assert(brief.includes('촬영하고 확인')&&brief.includes('화면')&&brief.includes('닫기'));
  assert(!brief.includes('사진 선택으로 전환'));measurements.push({before_intro_characters:beforeText.length,after_intro_characters:brief.length});checks.push('Automatic camera introduction is shorter and preserves capture/close positions.');
  await p.locator('#camera-repeat-guide').click();await p.waitForFunction(()=>__cameraTest.speech.filter(x=>x.purpose==='camera-intro').length>=2);
  const detailed=await p.evaluate(()=>__cameraTest.speech.filter(x=>x.purpose==='camera-intro').at(-1).text);
  assert(detailed.includes('고정하면 자동 확인')&&detailed.includes('사진 선택으로 전환')&&detailed.length>brief.length);checks.push('Explicit guidance replay retains detailed controls and available button positions.');
  await p.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('화면 왼쪽'));
  assert.match(await p.locator('#camera-status').textContent(),/카메라는 고정.*화면 오른쪽/);assert.equal(current.analyses,0);checks.push('Raw left-edge clipping requests screen-right product movement without automatic capture.');
  assert.equal(await p.evaluate(()=>__cameraTest.media.some(x=>x.audio)),false);assert.equal(await p.evaluate(()=>__cameraTest.mic),0);await current.context.close();
  const mirrored=await fixture({mirror:true}),m=mirrored.page;
  await m.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('화면 오른쪽의 글자'));
  assert.match(await m.locator('#camera-status').textContent(),/카메라는 고정.*화면 왼쪽/);assert.equal(mirrored.analyses,0);checks.push('Mirrored preview reverses horizontal image guidance once; physical body direction is never guessed.');await mirrored.context.close();
  const screen=await fixture({mode:'screen'}),s=screen.page;await s.waitForTimeout(700);
  assert.equal(await s.evaluate(()=>__cameraTest.speech.length),0);await s.locator('#camera-repeat-guide').click();await s.waitForFunction(()=>__cameraTest.speech.length>0);assert((await s.evaluate(()=>__cameraTest.speech.at(-1).text)).includes('고정하면 자동 확인'));checks.push('Screen mode stays silent until explicit guidance request.');await screen.context.close();
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);
  fs.writeFileSync(out,JSON.stringify({passed:true,checks,measurements,page_errors:errors,unexpected_requests:unexpected,new_model_api_calls:0,new_ocr_calls:0,real_devices_used:false,scope:'Local source served through intercepted requests; synthetic speech/canvas streams. Not physical-camera or blind-user usability evidence.'},null,2));
  console.log(JSON.stringify({passed:true,checks:checks.length,measurements}));
 }finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
