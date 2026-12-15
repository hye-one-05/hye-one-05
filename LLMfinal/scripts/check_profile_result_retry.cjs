// Isolated real-page regression. Every API, account, speech and media surface is synthetic.
'use strict';
const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),port=8898,base='http://127.0.0.1:'+port;
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const out=path.resolve(process.env.EYES_TEST_OUT||path.join(root,'.local/development_20261215/web_profile_retry'));
const names=['우유','땅콩','밀','대두','달걀','새우','오징어','게','조개류','쇠고기','돼지고기','닭고기','메밀','고등어','복숭아','토마토','호두','잣'];
const checks=[],errors=[],unexpected=[],external=[],apiCalls=[];
let mockGuestCleanupRequests=0;
const fixture=(id='profile-original',label='원래프로필',allergen='우유')=>({analysis_id:id,product_name:'합성 화면검사 상품',
 source_mode:'label',priority:'contains',speech:label+' '+allergen+' 함유 표시를 확인했어요.',
 allergen_results:[{allergen,decision:'CONTAINS'}],avoid_results:[],evidence:[],front_candidates:[],
 images:[{image_id:'synthetic-frame',size:[100,100]}],needs_additional_image:false,latency_seconds:0,
 source_scope_note:'합성 화면검사이며 실제 식품 판단이 아닙니다.'});
const reply=(route,value,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});
const defer=()=>{let resolve;const promise=new Promise(done=>resolve=done);return {promise,resolve};};
async function until(test){const start=Date.now();while(!test()){assert(Date.now()-start<5000,'Fixture request did not arrive');await new Promise(done=>setTimeout(done,10));}}
function staticServer(){
 return http.createServer((request,response)=>{
  const url=new URL(request.url,base);let relative;
  // Context teardown can remove browser routes before a keepalive cleanup is
  // delivered. Handle only this empty synthetic cleanup; never forward APIs.
  if(request.method==='POST'&&url.pathname==='/api/guest/end'){
   let bytes=0;request.on('data',chunk=>{bytes+=chunk.length;});
   request.on('end',()=>{
    if(bytes){unexpected.push('Nonempty guest cleanup in static fixture');response.writeHead(400);response.end();return;}
    mockGuestCleanupRequests++;response.writeHead(200,{'Content-Type':'application/json'});response.end('{"ok":true}');
   });return;
  }
  if(url.pathname==='/'||url.pathname==='/shop')relative='web/index.html';
  else if(url.pathname.startsWith('/static/'))relative='web/'+decodeURIComponent(url.pathname.slice(8));
  else if(url.pathname.startsWith('/branding/'))relative='assets/branding/'+decodeURIComponent(url.pathname.slice(10));
  else if(url.pathname.startsWith('/fonts/'))relative='assets/fonts/'+decodeURIComponent(url.pathname.slice(7));
  else{unexpected.push('Unmocked server request: '+url.pathname);response.writeHead(404);response.end();return;}
  const target=path.resolve(root,relative);
  if(!target.startsWith(root+path.sep)||!fs.existsSync(target)){response.writeHead(404);response.end();return;}
  const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.png':'image/png','.ttf':'font/ttf'};
  response.writeHead(200,{'Content-Type':types[path.extname(target)]||'application/octet-stream'});response.end(fs.readFileSync(target));
 });
}
async function run(){
 const server=staticServer();let browser,passed=false,failure=null;
 // A busy port is an error. Never stop or replace another local service.
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(port,'127.0.0.1',resolve);});
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});
  async function scenario(name,handlers,body){
   const context=await browser.newContext({viewport:{width:1280,height:900},serviceWorkers:'block'}),page=await context.newPage();
   const calls=[];
   page.on('pageerror',error=>errors.push({name,message:error.message}));
   await context.addInitScript(()=>{
    window.__spoken=[];window.__mediaCalls=0;window.__cancels=0;
    sessionStorage.setItem('eyes-access-mode','screen');
    window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
    Object.defineProperty(window,'speechSynthesis',{value:{cancel(){window.__cancels++;},getVoices(){return [{lang:'ko-KR',localService:true}];},addEventListener(){},speak(utterance){window.__spoken.push(utterance.text);queueMicrotask(()=>{utterance.onstart?.();utterance.onend?.();});}}});
    Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia(){window.__mediaCalls++;return Promise.reject(new Error('Media forbidden in this fixture'));},async enumerateDevices(){return [];}}});
   });
   await page.route('**/*',async route=>{
    const url=new URL(route.request().url());
    if(url.origin!==base){external.push(url.origin);await route.abort();return;}
    if(!url.pathname.startsWith('/api/')){await route.continue();return;}
    const call={scenario:name,path:url.pathname,method:route.request().method()};
    if(call.method!=='GET')try{call.body=route.request().postDataJSON();}catch{}
    calls.push(call);apiCalls.push(call);
    if(handlers[url.pathname]){await handlers[url.pathname](route,call);return;}
    if(url.pathname==='/api/health'){await reply(route,{privacy_mode:'guest_memory_only_v1',allergens:names,offline_demo:true,external_ai_enabled:false});return;}
    if(url.pathname==='/api/samples'){await reply(route,[{id:'fixture',name:'합성 UI 예시',default_view:'full',replay_mode:false}]);return;}
    if(url.pathname==='/api/account/me'){await reply(route,{user:null});return;}
    if(url.pathname==='/api/guest/end'){await reply(route,{ok:true});return;}
    if(url.pathname==='/api/analyze-sample'){await reply(route,fixture());return;}
    unexpected.push(name+': '+url.pathname);await reply(route,{detail:'Unexpected fixture request'},500);
   });
   try{
    await page.goto(base+'/shop');await page.waitForFunction(()=>window.EyesAccount?.ready&&document.querySelector('#sample-select option'));
    await page.evaluate(()=>EyesApp.applyPreferences({allergens:['우유'],avoid_ingredients:[],sugar_limit_g_per_100g:null}));
    await page.locator('.sample-demo summary').click();await page.locator('#sample-button').click();await page.locator('#result').waitFor({state:'visible'});
    await body(page,calls);
    assert.equal(await page.evaluate(()=>window.__mediaCalls),0);checks.push({name,passed:true});
   }finally{await context.close();}
  }
  async function change(page,allergen){await page.evaluate(value=>{EyesApp.applyPreferences({allergens:[value],avoid_ingredients:[],sugar_limit_g_per_100g:null});void changedProfile();},allergen);}

  await scenario('failure hides stale warnings and speech; same-analysis retry succeeds',{
   '/api/rephrase':async(route,call)=>{const count=apiCalls.filter(x=>x.scenario===call.scenario&&x.path==='/api/rephrase').length;await reply(route,count<=2?{detail:'합성 연결 실패'}:fixture(call.body.analysis_id,'새프로필',call.body.profile.allergens[0]),count<=2?503:200);}
  },async(page,calls)=>{
   await page.locator('#warnings-details-open').click();
   await page.evaluate(()=>{window.__spoken=[];});await change(page,'땅콩');
   await page.locator('#retry-profile-result').waitFor({state:'visible'});await page.waitForFunction(()=>!document.getElementById('retry-profile-result').disabled);
   assert.equal(await page.evaluate(()=>EyesApp.latest),null);
   assert(await page.locator('#result').isHidden());assert(await page.locator('#nav-result').isDisabled());
   assert(await page.locator('#warnings-details-dialog').isHidden());
   assert.equal(await page.locator('#profile-result-status').getAttribute('aria-live'),'polite');
   await page.evaluate(()=>{document.getElementById('speak').click();EyesAccess.repeat();});
   assert(!(await page.evaluate(()=>window.__spoken.join(' '))).includes('원래프로필'));
   await change(page,'밀');await until(()=>calls.filter(x=>x.path==='/api/rephrase').length===2);
   await page.waitForFunction(()=>!document.getElementById('retry-profile-result').disabled);
   assert.equal(await page.evaluate(()=>EyesApp.latest),null);
   await page.setViewportSize({width:390,height:844});await page.evaluate(()=>document.documentElement.style.fontSize='200%');
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
   await page.getByRole('button',{name:'안내 다시 불러오기',exact:true}).focus();await page.keyboard.press('Enter');
   await page.waitForFunction(()=>EyesApp.latest?.speech.startsWith('새프로필'));
   assert(await page.locator('#profile-result-recovery').isHidden());assert(await page.locator('#result').isVisible());
   assert.equal(await page.evaluate(()=>EyesApp.latest.analysis_id),'profile-original');
   assert((await page.locator('#warnings-summary').innerText()).includes('밀'));
   const retry=calls.filter(x=>x.path==='/api/rephrase');assert.equal(retry.length,3);
   assert(retry.every(x=>x.body.analysis_id==='profile-original'));
   assert.deepEqual(retry.map(x=>x.body.profile.allergens[0]),['땅콩','밀','밀']);
   assert.equal(calls.filter(x=>x.path==='/api/analyze-sample').length,1);
   await page.evaluate(()=>{window.__spoken=[];document.getElementById('speak').click();});
   assert((await page.evaluate(()=>window.__spoken.join(' '))).includes('새프로필'));
  });

  const queued=[];
  await scenario('newer profile wins over late obsolete success and failure',{
   '/api/rephrase':async(route,call)=>{const gate=defer();queued.push({route,call,gate});await gate.promise;}
  },async page=>{
   await change(page,'땅콩');await until(()=>queued.length===1);await change(page,'밀');await until(()=>queued.length===2);
   await reply(queued[1].route,fixture('profile-original','최신밀','밀'));queued[1].gate.resolve();
   await page.waitForFunction(()=>EyesApp.latest?.speech.startsWith('최신밀'));
   await reply(queued[0].route,fixture('profile-original','폐기할땅콩','땅콩'));queued[0].gate.resolve();
   await page.waitForTimeout(30);assert((await page.evaluate(()=>EyesApp.latest.speech)).startsWith('최신밀'));
   await change(page,'우유');await until(()=>queued.length===3);await change(page,'대두');await until(()=>queued.length===4);
   await reply(queued[3].route,fixture('profile-original','최신대두','대두'));queued[3].gate.resolve();
   await page.waitForFunction(()=>EyesApp.latest?.speech.startsWith('최신대두'));
   await reply(queued[2].route,{detail:'폐기할 이전 오류'},503);queued[2].gate.resolve();
   await page.waitForTimeout(30);assert(await page.locator('#error').isHidden());
   assert((await page.evaluate(()=>EyesApp.latest.speech)).startsWith('최신대두'));
  });

  const resetGate=defer();let resetRoute;
  await scenario('reset clears private retry and ignores late response',{
   '/api/rephrase':async route=>{resetRoute=route;await resetGate.promise;}
  },async page=>{
   await change(page,'땅콩');await until(()=>Boolean(resetRoute));await page.locator('#top-new-analysis').click();
   await reply(resetRoute,fixture('profile-original','폐기할리셋응답','땅콩'));resetGate.resolve();
   await page.waitForTimeout(30);assert.equal(await page.evaluate(()=>EyesApp.latest),null);
   assert(await page.locator('#result').isHidden());assert(await page.locator('#profile-result-recovery').isHidden());
   assert(!(await page.evaluate(()=>window.__spoken.join(' '))).includes('폐기할리셋응답'));
  });

  const photoGate=defer();let previousRoute,photos=0;
  await scenario('new analysis replaces pending-profile source and rejects its late response',{
   '/api/rephrase':async route=>{previousRoute=route;await photoGate.promise;},
   '/api/analyze-sample':route=>reply(route,++photos===1?fixture():fixture('profile-new','새상품','땅콩'))
  },async(page,calls)=>{
   await change(page,'땅콩');await until(()=>Boolean(previousRoute));await page.locator('#sample-button').click();
   await page.waitForFunction(()=>EyesApp.latest?.analysis_id==='profile-new');
   await reply(previousRoute,fixture('profile-original','폐기할이전상품','땅콩'));photoGate.resolve();
   await page.waitForTimeout(30);assert.equal(await page.evaluate(()=>EyesApp.latest.analysis_id),'profile-new');
   assert(await page.locator('#profile-result-recovery').isHidden());assert.equal(calls.filter(x=>x.path==='/api/analyze-sample').length,2);
  });

  const candidates={...fixture(),source_mode:'capture_request',priority:'unknown',allergen_results:[],
   front_scan_deferred:true,needs_additional_image:true,front_candidates:[{id:'fixture-product',name:'합성 상품 후보',quantity:'80g',manufacturer:'합성 제조사'}]};
  await scenario('profile retry retains quick candidates; full search stays explicit',{
   '/api/analyze-sample':route=>reply(route,candidates),
   '/api/rephrase':(route,call)=>reply(route,{...candidates,speech:'새프로필 후보 확인',analysis_id:call.body.analysis_id}),
   '/api/restart-from-image':(route,call)=>{assert.equal(call.body.front_mode,'full');assert.equal(call.body.analysis_id,'profile-original');return reply(route,fixture('profile-refined','명시적정밀검색','땅콩'));}
  },async(page,calls)=>{
   await page.locator('#front-candidates-dialog').waitFor({state:'visible'});await change(page,'땅콩');
   await page.waitForFunction(()=>EyesApp.latest?.speech==='새프로필 후보 확인');await page.locator('#front-candidates-dialog').waitFor({state:'visible'});
   assert.equal(calls.filter(x=>x.path==='/api/restart-from-image').length,0);assert(await page.locator('#front-refine').isVisible());
   await page.locator('#front-refine').click();await page.waitForFunction(()=>EyesApp.latest?.analysis_id==='profile-refined');
   assert.equal(calls.filter(x=>x.path==='/api/restart-from-image').length,1);
  });

 }catch(error){failure=error;
 }finally{
  try{
   await browser?.close();await new Promise(resolve=>server.close(resolve));
   // Include errors and requests emitted during page/browser teardown too.
   assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(external,[]);
  }catch(error){failure??=error;}
  passed=!failure;
  fs.mkdirSync(out,{recursive:true});fs.writeFileSync(path.join(out,'checks.json'),JSON.stringify({passed,
   scope:'Fresh headless page with a static loopback fixture; all APIs, accounts, media and speech mocked. No application server, DB, OCR or model API.',
   base,checks,page_errors:errors,unexpected_requests:unexpected,external_requests:external,
   mock_guest_cleanup_requests:mockGuestCleanupRequests,failure:failure?.message||null,
   real_accounts_used:false,physical_media_calls:0,new_model_calls:0,new_ocr_calls:0,api_calls:apiCalls},null,2));
 }
 if(failure)throw failure;
 console.log(JSON.stringify({passed,checks:checks.length,output:path.join(out,'checks.json')}));
}
run().catch(error=>{console.error(error.stack);process.exitCode=1;});
