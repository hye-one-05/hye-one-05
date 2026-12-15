// Record only the EYES page. User controls F8/F9 and shows one actual product.
const fs=require('node:fs'),path=require('node:path'),{spawn}=require('node:child_process');
const root=path.resolve(__dirname,'..'),rt='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies';
process.env.PLAYWRIGHT_BROWSERS_PATH=path.join(root,'.local/browser-tools');
const {chromium}=require(rt+'/node/node_modules/playwright');
const demoDay=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date()).replace(/-/g,'');
const out=path.join(root,'output/demo',demoDay,'physical_'+new Date().toISOString().replace(/[:.]/g,'-'));fs.mkdirSync(out,{recursive:true});
function demoOrigin(){
 let value=process.env.EYES_DEMO_URL;
 if(!value){try{value=JSON.parse(fs.readFileSync(path.join(root,'experiments/laptop_service/launch.json'),'utf8')).url;}catch{}}
 const target=new URL(value||'http://127.0.0.1:8783');
 if(target.protocol!=='http:'||!['127.0.0.1','localhost'].includes(target.hostname)||target.username||target.password)throw Error('Use the local EYES service for recording.');
 return target.origin;
}
const base=demoOrigin(),python=path.join(root,'.venv/Scripts/python.exe');let browser,context,page,audio,starting=false,finished=false,started=false;let complete;
const state={state:'preparing',base,product:'도도한 나쵸',microphone_input_enabled:true,microphone_recorded:false,camera_emulated:false,markers:[],analysis:[],errors:[],run_directory:out};
const save=()=>{fs.writeFileSync(path.join(out,'session.json'),JSON.stringify(state,null,2));fs.writeFileSync(path.join(root,'experiments/demo_readiness/physical_recording_latest.json'),JSON.stringify({run_directory:out,state:state.state,video:state.final_file||null},null,2));};
const mark=title=>{if(started&&!finished){state.markers.push({wall_ms:Date.now(),title});save();}};
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function begin(){
 if(started||starting||finished)return;starting=true;
 const health=await(await page.request.get(base+'/api/health')).json();if(health.api_mode!=='free'||health.paid_api_enabled)throw Error('Free-only service policy is required.');
 state.api_attempts_before=health.budget.generation_attempts;
 audio=spawn(python,['-X','utf8',path.join(root,'scripts/demo_audio_capture.py'),out],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});
 let audioError='';audio.stderr.on('data',x=>audioError+=x.toString());
 for(let i=0;i<100&&!fs.existsSync(path.join(out,'audio_ready.json'));i++){if(audio.exitCode!=null)throw Error('Audio capture failed: '+audioError.slice(-200));await wait(100);}
 if(!fs.existsSync(path.join(out,'audio_ready.json')))throw Error('Speaker capture did not become ready.');
 state.marker_start_wall_ms=Date.now();
 await page.evaluate(()=>{const n=document.createElement('div');n.id='eyes-record-sync';n.style.cssText='position:fixed;top:0;left:0;width:64px;height:64px;background:#ff00ff;z-index:2147483647;pointer-events:none';document.body.append(n);});await wait(650);
 await page.evaluate(()=>document.getElementById('eyes-record-sync')?.remove());state.marker_end_wall_ms=Date.now();started=true;starting=false;state.state='recording';mark('01 안내 방식 선택 · 로그인');await page.evaluate(()=>document.title='녹화 중 · F9를 누르면 종료');save();
 setTimeout(()=>{if(!finished)finish().catch(fail);},10*60*1000).unref();
}
async function finish(){
 if(!started||finished)return;finished=true;state.finished_wall_ms=Date.now();state.state='encoding';fs.writeFileSync(path.join(out,'audio.stop'),'stop');
 const h=await(await page.request.get(base+'/api/health')).json();state.api_attempt_delta=h.budget.generation_attempts-state.api_attempts_before;
 const video=page.video();await context.close();context=null;const raw=path.join(out,'actual_ui.webm');await video.saveAs(raw);state.raw_video=raw;save();
 for(let i=0;i<100&&!fs.existsSync(path.join(out,'audio_finished.json'));i++)await wait(100);
 if(!fs.existsSync(path.join(out,'audio_finished.json')))throw Error('Audio capture did not close cleanly.');
 const encode=spawn(python,['-X','utf8',path.join(root,'scripts/produce_live_demo.py'),out],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});let stdout='',stderr='';encode.stdout.on('data',x=>stdout+=x.toString());encode.stderr.on('data',x=>stderr+=x.toString());
 const code=await new Promise(r=>encode.on('exit',r));if(code!==0)throw Error('Encoding failed: '+stderr.slice(-1000));const report=JSON.parse(fs.readFileSync(path.join(out,'production.json'),'utf8'));state.state=report.actual_audio_detected?'complete':'needs_audio_check';state.final_file=report.file;save();console.log(JSON.stringify({state:state.state,file:report.file,duration:report.duration_seconds}));await browser.close();complete();
}
async function fail(e){state.state='error';state.errors.push(String(e.message||e));save();console.error(String(e.stack||e));if(audio&&!audio.killed)fs.writeFileSync(path.join(out,'audio.stop'),'stop');if(browser)await browser.close().catch(()=>{});complete?.();}
(async()=>{
 browser=await chromium.launch({channel:'chrome',headless:false,args:['--start-maximized','--autoplay-policy=no-user-gesture-required','--disable-background-timer-throttling','--disable-renderer-backgrounding']});
 context=await browser.newContext({viewport:null,recordVideo:{dir:path.join(out,'raw'),size:{width:1440,height:810}}});
 // Profile speech input needs microphone permission; the recorder still taps
 // speaker loopback only and never adds the microphone to the video audio.
 await context.grantPermissions(['camera','microphone'],{origin:base});
 await context.route('**/*',r=>{const u=new URL(r.request().url());return u.origin===base||['blob:','data:'].includes(u.protocol)?r.continue():r.abort();});
 await context.exposeBinding('eyesRecordingControl',(_,command)=>{if(command==='begin')begin().catch(fail);if(command==='finish')setTimeout(()=>finish().catch(fail),100);});
 await context.exposeBinding('eyesRecordingMark',(_,title)=>mark(title));
 await context.addInitScript(()=>{
  document.addEventListener('keydown',e=>{if(e.key==='F8'||e.key==='F9'){e.preventDefault();window.eyesRecordingControl(e.key==='F8'?'begin':'finish');}},true);
  document.addEventListener('click',e=>{const id=e.target.closest('button')?.id;if(['entry-mode-voice','entry-mode-screen'].includes(id))window.eyesRecordingMark('01 안내 방식 선택');if(['entry-login','entry-submit'].includes(id))window.eyesRecordingMark('01 로그인 · 저장된 프로필 불러오기');if(['nav-profile','profile-toggle','profile-tab-allergens','profile-register'].includes(id))window.eyesRecordingMark('02 알레르기 항목 선택 · 시연용 설정');if(['camera-button','start-shopping'].includes(id))window.eyesRecordingMark('03 도도한 나쵸 · 실제 카메라로 확인');if(id==='additional-camera')window.eyesRecordingMark('04 원재료·알레르기 표시 추가 확인');if(['speak','replay'].includes(id))window.eyesRecordingMark('05 개인별 주의사항 · 실제 한국어 음성 안내');},true);
  window.addEventListener('eyes-analysis-busy',e=>{if(e.detail.busy)window.eyesRecordingMark('상품 표시정보 분석 중');else if(window.EyesApp?.latest)window.eyesRecordingMark('판정 결과 · 개인별 주의사항과 출처 확인');});
 });
 state.video_origin_wall_ms=Date.now();page=await context.newPage();page.on('pageerror',e=>{state.errors.push(e.message);save();});page.on('domcontentloaded',()=>{if(started&&!finished)page.evaluate(()=>document.title='녹화 중 · F9를 누르면 종료').catch(()=>{});});
 page.on('response',async r=>{if(r.request().method()!=='POST'||!r.url().startsWith(base+'/api/'))return;try{const data=await r.json();if(data.analysis_id){state.analysis.push({at:Date.now(),source_mode:data.source_mode,product_name:data.product_name,priority:data.priority,speech:data.speech,allergen_results:data.allergen_results});save();}}catch{}});
 const nativeWindow=await context.newCDPSession(page);const {windowId}=await nativeWindow.send('Browser.getWindowForTarget');await nativeWindow.send('Browser.setWindowBounds',{windowId,bounds:{windowState:'maximized'}});await nativeWindow.detach();
 await page.goto(base,{waitUntil:'networkidle'});state.window_metrics=await page.evaluate(()=>({width:innerWidth,height:innerHeight,available_width:screen.availWidth,available_height:screen.availHeight,device_pixel_ratio:devicePixelRatio}));state.permissions=await page.evaluate(async()=>({camera:(await navigator.permissions.query({name:'camera'})).state,microphone:(await navigator.permissions.query({name:'microphone'})).state}));await page.evaluate(()=>document.title='EYES 시연 준비 · F8 시작 / F9 종료');state.state='ready';save();console.log(JSON.stringify({state:'ready',run_directory:out,url:base,window_metrics:state.window_metrics,permissions:state.permissions,hotkeys:{start:'F8',stop:'F9'},real_camera:true,microphone_input_enabled:true,microphone_recorded:false}));
 await new Promise(resolve=>{complete=resolve;browser.on('disconnected',()=>{if(!finished){state.state='closed_before_finish';save();}resolve();});});
})().catch(fail);
