// Mocked live OCR/analysis validates camera UI and TTS events, not real hardware.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const {measure}=require('../web/camera_quality.js');
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8765',checks=[],audits=[],errors=[];
function frame(value,pattern=false){const p=new Uint8ClampedArray(64*48*4);for(let i=0;i<64*48;i++){let v=pattern?(i%64%8<4?70:190):value;p.set([v,v,v,255],i*4);}return p;}
assert.equal(measure(frame(5),64,48).code,'dark');assert.equal(measure(frame(250),64,48).code,'bright');assert.equal(measure(frame(120),64,48).code,'unclear');
const sharp=measure(frame(0,true),64,48);assert(sharp.ready);assert.equal(measure(frame(0,true),64,48,new Uint8Array(64*48)).code,'motion');checks.push('dark, glare, flat image, moving image and stable detailed image hints');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true}),p=await browser.newPage({viewport:{width:1366,height:768}});p.on('pageerror',e=>errors.push(e.message));
 const before=(await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts;let frameCalls=0,captures=[],mode='need_label',releaseLate;
 async function audit(name){await p.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});const r=await p.evaluate(()=>axe.run());audits.push({name,violations:r.violations});assert.equal(r.violations.length,0,JSON.stringify(r.violations.map(x=>x.id)));}
 try{
  await p.addInitScript(()=>{
   window.__tts=[];window.__cancel=0;window.__tracks=[];window.__mode='detail';window.__canvas=null;
   speechSynthesis.speak=u=>{window.__tts.push(u.text);u.onstart?.();};speechSynthesis.cancel=()=>window.__cancel++;
   Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
    const c=document.createElement('canvas');c.width=640;c.height=480;window.__canvas=c;
    function draw(){const ctx=c.getContext('2d');ctx.fillStyle=window.__mode==='dark'?'#080808':'#999999';ctx.fillRect(0,0,640,480);if(window.__mode==='detail'){ctx.fillStyle='#222222';for(let x=50;x<590;x+=25)ctx.fillRect(x,60,10,350);ctx.fillStyle='#eeeeee';ctx.font='40px sans-serif';ctx.fillText('LABEL 80g',90,220);}}
    draw();const timer=setInterval(draw,100),s=c.captureStream(10);window.__tracks.push(...s.getTracks());for(const t of s.getTracks()){const stop=t.stop.bind(t);t.stop=()=>{clearInterval(timer);stop();};}return s;
   },configurable:true});
  });
  await p.route('**/api/camera-check',async route=>{
   frameCalls++;const selected=mode;if(selected==='late')await new Promise(resolve=>releaseLate=resolve);
   try{await route.fulfill({json:{code:selected==='ready'?'text_ready':'need_label',ready:selected==='ready',message:selected==='ready'?'표시 글자 일부가 읽힙니다. 고정하고 촬영해 주세요.':'원재료 표시를 확인하지 못했어요. 상품을 돌려 뒷면 원재료 표시를 비춰 주세요.'}});}catch{}
  });
  await p.route('**/api/analyze',async route=>{
   const body=route.request().postDataBuffer().toString('utf8');captures.push({additional:body.includes('previous_id'),replace:body.includes('replace_additional')});
   await route.fulfill({json:{analysis_id:'qa-'+captures.length,source_mode:'label',priority:'contains',product_name:'가상 시험 상품',allergen_results:[{allergen:'우유',decision:'CONTAINS'}],speech:'이번 사진의 표시에서 우유 함유 표시를 확인했습니다.',needs_additional_image:true,requested_region:'원재료·알레르기 표시',images:captures.length>1?[{image_id:'first'},{image_id:'second'}]:[{image_id:'first'}],evidence:[],label_check:{scope:'자동 OCR 시험',ocr_lines:[{text:'우유 함유'}]}}});
  });
  await p.goto(base+'/shop');await p.waitForFunction(()=>window.EyesCamera&&document.body.classList.contains('single-screen'));
  await p.locator('#camera-button').click();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);await audit('camera-guidance-desktop');
  await p.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('뒷면'),{timeout:12000});assert(frameCalls>=1);assert(await p.locator('#camera-guide-voice').isChecked());checks.push('stable preview requests local framing check and shows specific label rotation hint');
  const count=await p.evaluate(()=>window.__tts.length);await p.locator('#camera-repeat-guide').click();await p.waitForFunction(n=>window.__tts.length===n+1,count);assert((await p.evaluate(()=>window.__tts.at(-1))).includes('뒷면'));checks.push('guidance is Korean TTS, with explicit replay');
  await p.locator('#camera-guide-voice').uncheck();const muted=await p.evaluate(()=>window.__tts.length);await p.evaluate(()=>window.__mode='dark');await p.waitForFunction(()=>document.getElementById('camera-status').textContent.includes('어두워'));await p.waitForTimeout(1800);assert.equal(await p.evaluate(()=>window.__tts.length),muted);checks.push('dark preview gives actionable visual guidance; voice switch mutes speech');
  await p.setViewportSize({width:390,height:844});await audit('camera-guidance-mobile');const box=await p.locator('#camera-capture').boundingBox();assert(box.y>=0&&box.y+box.height<=844);fs.mkdirSync(path.join(root,'output/screenshots'),{recursive:true});await p.screenshot({path:path.join(root,'output/screenshots/camera-guidance-mobile.png')});
  await p.locator('#camera-auto').click();await p.waitForTimeout(1500);assert.equal(captures.length,0);checks.push('automatic capture rejects dark frames and mobile capture button remains visible');
  await p.locator('#camera-close').click();assert(await p.evaluate(()=>window.__tracks.every(t=>t.readyState==='ended')));
  mode='late';await p.evaluate(()=>window.__mode='detail');await p.locator('#camera-button').click();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);for(let i=0;!releaseLate&&i<80;i++)await p.waitForTimeout(100);assert(releaseLate);await p.locator('#camera-close').click();releaseLate();await p.waitForTimeout(300);assert(!(await p.locator('#camera-dialog').evaluate(e=>e.open)));checks.push('closing preview cancels pending check, stops camera tracks and discards late guidance');
  mode='ready';await p.locator('#camera-button').click();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);await p.locator('#camera-auto').click();await p.locator('#camera-dialog').waitFor({state:'hidden',timeout:15000});await p.locator('#result').waitFor();assert.equal(captures.length,1);checks.push('stable readable preview captures once, then stops the camera');
  async function manual(){const response=p.waitForResponse(r=>r.url().endsWith('/api/analyze'));await p.locator('#camera-capture').click();await response;await p.waitForFunction(()=>document.getElementById('busy').hidden);}
  await p.locator('#additional-camera').click();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);assert((await p.locator('#camera-description').innerText()).includes('원재료'));await manual();assert(captures[1].additional);
  await p.locator('#additional-camera').click();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled);await manual();assert(captures[2].replace);assert(captures[2].additional);checks.push('follow-up label capture sends previous session; retry replaces last photo');
  await p.locator('.evidence-details summary').click();await p.locator('#evidence-list details summary').click();assert((await p.locator('#evidence-list').innerText()).includes('우유 함유'));await audit('photo-ocr-evidence');checks.push('recognized photo text is accessible separately from verified decisions');
  assert.deepEqual(errors,[]);assert.equal((await(await p.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
 }finally{releaseLate?.();await browser.close();fs.mkdirSync(path.join(root,'experiments/label_guidance'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/label_guidance/browser.json'),JSON.stringify({checks,audits,page_errors:errors,new_gemini_calls:0,scope:'synthetic camera, mocked framing OCR/analysis and TTS calls; no real-camera, spoken-audio or clinical validation'},null,2));}
 console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
