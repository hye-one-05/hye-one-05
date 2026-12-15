// UI fixtures only. No real camera, account, OCR or model call.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const base=process.env.EYES_TEST_URL||'http://127.0.0.1:8897';
const out=path.resolve(process.env.EYES_TEST_OUT||path.resolve(__dirname,'../.local/development_20261215/front-web'));
fs.mkdirSync(out,{recursive:true});
const pending={analysis_id:'ui-only-quick',source_mode:'capture_request',priority:'unknown',product_name:null,
 images:[{image_id:'ui-only-image'}],evidence:[],allergen_results:[{allergen:'우유',decision:'UNKNOWN'}],
 front_candidates:[{id:'ui-only-choice',name:'시험용 과자',quantity:'40g',manufacturer:'시험용'}],
 needs_additional_image:true,catalog_lookup:{status:'identity_incomplete',front_scan_deferred:true},
 front_scan_mode:'quick',front_scan_deferred:true,speech:'상품 후보를 확인해 주세요.'};
const full={...pending,analysis_id:'ui-only-full',front_scan_mode:'full',front_scan_deferred:false,
 catalog_lookup:{status:'identity_incomplete',front_scan_deferred:false}};
const photo={name:'ui-only.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')};
let browser;
(async()=>{
 const health=await(await fetch(base+'/api/health')).json(),checks=[],errors=[];
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});
  const p=await browser.newPage({viewport:{width:1440,height:810}});
  p.on('pageerror',error=>errors.push(error.message));
  await p.addInitScript(()=>{
   sessionStorage.setItem('eyes-access-mode','voice');window.__tts=[];
   window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
   speechSynthesis.getVoices=()=>[{lang:'ko-KR',name:'Test Korean',localService:true}];
   speechSynthesis.speak=u=>{window.__tts.push(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),1);};
   speechSynthesis.cancel=()=>{};
  });
  let next=pending,mode='success',posts=0,recoveryReady=false,requestId;
  await p.route('**/api/**',async route=>{
   const req=route.request(),url=new URL(req.url());
   if(url.pathname==='/api/account/me')return route.fulfill({json:{user:null}});
   if(url.pathname==='/api/analyze'){
    assert.match(req.postData(),/name="front_mode"\r\n\r\nquick/);
    return route.fulfill({json:structuredClone(next)});
   }
   if(url.pathname==='/api/restart-from-image'){
    posts++;const body=req.postDataJSON();
    assert.equal(body.front_mode,'full');assert.equal(body.analysis_id,pending.analysis_id);
    assert.equal(body.image_index,0);assert.deepEqual(body.profile.allergens,['우유']);
    assert.match(body.request_id,/^[a-f0-9]{32}$/);requestId=body.request_id;
    if(mode==='lost')return route.abort('failed');
    if(mode==='failed')return route.fulfill({status:503,json:{detail:'시험용 연결 실패'}});
    return route.fulfill({json:structuredClone(full)});
   }
   if(url.pathname.startsWith('/api/analysis-progress/')){
    assert.equal(url.pathname.split('/').pop(),requestId);
    return route.fulfill({json:recoveryReady?{state:'complete',result:full}:{state:'running',message:'추가 검색 중'}});
   }
   if(req.method()!=='GET')return route.fulfill({json:{ok:true}});
   return route.continue();
  });
  await p.goto(base+'/shop');
  await p.waitForFunction(()=>window.EyesAccount?.ready&&document.body.classList.contains('single-screen'));
  await p.evaluate(()=>{EyesApp.applyPreferences({allergens:['우유'],avoid_ingredients:[],auto_voice:true});EyesCamera.open=()=>{};});
  async function analyze(value=pending){next=value;await p.locator('#file-input').setInputFiles(photo);await p.locator('#analyze-button').click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest);}
  async function reset(){await p.evaluate(()=>EyesApp.reset());}
  await analyze();assert(await p.locator('#front-refine').isVisible());
  await p.waitForFunction(()=>window.__tts.some(s=>s.includes('정밀하게 다시 찾기')));
  assert(!(await p.evaluate(()=>window.__tts.join(' '))).includes('우유 함유'));
  for(const viewport of [{width:1440,height:810},{width:320,height:667}]){
   await p.setViewportSize(viewport);
   const box=await p.locator('#front-refine').boundingBox();assert(box&&box.width>=44&&box.height>=44);
   assert(await p.locator('#front-refine').evaluate(e=>e.closest('dialog').scrollHeight<=e.closest('dialog').clientHeight||getComputedStyle(e.closest('dialog')).overflowY==='auto'));
  }
  checks.push('quick multipart, deferred-only refinement and spoken option; no food claims for candidates');
  await p.locator('#front-refine').click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest.analysis_id==='ui-only-full');
  assert.equal(posts,1);assert(await p.locator('#front-refine').isHidden());
  checks.push('explicit full search sends one tracked request and replaces quick candidates');
  await reset();mode='failed';await analyze();await p.locator('#front-refine').click();
  await p.waitForFunction(()=>!EyesApp.working&&!document.getElementById('error').hidden);
  assert.equal(await p.evaluate(()=>EyesApp.latest.analysis_id),pending.analysis_id);
  assert(await p.locator('#front-candidates-open').isEnabled());
  checks.push('known failure keeps original candidates and allows explicit next action');
  await reset();mode='lost';await analyze();await p.locator('#front-refine').click();
  await p.waitForFunction(()=>!EyesApp.working&&!document.getElementById('request-recovery').hidden);
  const sent=posts;assert(await p.locator('#front-candidates-open').isDisabled());
  recoveryReady=true;await p.locator('#recover-analysis').click();
  await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest.analysis_id==='ui-only-full');
  assert.equal(posts,sent);checks.push('lost response recovers existing request without a second POST or stale confirmation');
  for(const value of [{...pending,replay_mode:true},{...pending,source_mode:'catalog'},full]){
   await reset();await analyze(value);assert(await p.locator('#front-refine').isHidden());
  }
  checks.push('replay, confirmed DB and already-full results cannot refine');
  const after=await(await fetch(base+'/api/health')).json();
  assert.equal(after.budget.generation_attempts,health.budget.generation_attempts);assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:true,checks,page_errors:errors,external_calls:0,scope:'Synthetic browser response and speech fixture, not recognition or real listening performance.'},null,2));
  console.log(JSON.stringify({passed:true,checks:checks.length,external_calls:0}));
 }finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
