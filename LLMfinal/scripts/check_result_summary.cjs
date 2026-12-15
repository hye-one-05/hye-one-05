// Result-summary browser regression. All judgments, accounts, APIs and media are synthetic.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const base=(process.env.EYES_TEST_URL||'http://127.0.0.1:8788').replace(/\/$/,'');
const origin=new URL(base);
assert(origin.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(origin.hostname),'Use loopback test origin');
const out=path.resolve(process.env.EYES_TEST_OUT||path.join(root,'experiments/result_summary_20261203'));
fs.mkdirSync(out,{recursive:true});
const cases=[],audits=[],errors=[],unexpected=[],external=[];
const allergens=['우유','대두','밀','땅콩','호두','새우','게','메밀','복숭아','아황산류'];
const avoids=['가상시험용매우긴이름카페인원료','합성향료','가상시험용긴복합조미원료','인공감미료','가상시험용긴착색료원료'];
const ordinary={analysis_id:'summary_virtual_ordinary',source_mode:'label',priority:'contains',
 product_name:'요약 검사용 가상 과자',net_quantity:'80g',evidence:[],front_candidates:[],
 images:[{image_id:'summary_virtual_frame',size:[640,480]}],
 allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'밀',decision:'MAY_CONTAIN'},{allergen:'땅콩',decision:'UNKNOWN'}],
 avoid_results:[{ingredient:avoids[0],decision:'UNKNOWN'}],
 sugar:{value_g:2.4,basis:'100g당'},needs_additional_image:true,requested_region:'원재료·알레르기 표시',
 next_capture_instruction:'같은 가상 상품의 뒷면 원재료·알레르기 표시를 보여 주세요.',
 source_scope_note:'가상 화면검사 응답입니다. 실제 상품·식품 표시가 아닙니다.',
 speech:'요약 검사용 가상 과자입니다. 가상 응답에는 우유 함유 표시와 밀 혼입 가능성 표시가 있어요. 땅콩과 기피 성분의 정보는 확인이 어려우니 주의해 주세요.'};
const many={...ordinary,analysis_id:'summary_virtual_many',product_name:'긴 이름 줄바꿈 검사용 가상 복합원료 과자',
 allergen_results:allergens.map((allergen,i)=>({allergen,decision:['CONTAINS','MAY_CONTAIN','UNKNOWN','NOT_DECLARED_IN_READ_LABEL'][i%4],
  ...(i===4?{source_kind:'composition_statement',ingredient_text:'가상시험용긴이름복합원재료',percent:12.5}:{}),
  ...(i===6?{source_conflict:true}:{})})),
 avoid_results:avoids.map((ingredient,i)=>({ingredient,decision:i<2?'FOUND':'UNKNOWN'})),
 speech:'긴 이름 줄바꿈 검사용 가상 복합원료 과자입니다. 가상의 함유·혼입·정보 부족·기피 조건 15개를 화면에 보존하는 검사입니다.'};
const fallback={...ordinary,analysis_id:'summary_virtual_fallback',processing_notice:'AI 연결이 지연되어 무료 로컬 OCR로 확인한 표시만 안내해요. 다시 촬영하면 추가로 확인할 수 있어요.'};
const scenarios=[['ordinary',ordinary],['many-15',many],['local-fallback',fallback]];
const viewports=[{width:1440,height:900,phone:false},{width:390,height:844,phone:true},{width:320,height:667,phone:true}];
const photo={name:'synthetic-summary.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')};
let browser;
function save(extra={}){fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:false,base,cases,audits,page_errors:errors,unexpected_requests:unexpected,blocked_external_requests:external,...extra},null,2));}
async function audit(page,name){
 if(!await page.evaluate(()=>Boolean(window.axe)))await page.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});
 const result=await page.evaluate(()=>axe.run());
 const violations=result.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}));
 audits.push({name,violations});save();assert.deepEqual(violations,[],name+' accessibility violations');
}
async function fit(page,name){
 const metrics=await page.evaluate(()=>{
  const r=document.getElementById('result'),b=r.getBoundingClientRect(),frame=window.EyesPhonePreview?.active?EyesPhonePreview.rect:null;
  const dialogs=[...document.querySelectorAll('dialog[open]')].map(n=>{const d=n.getBoundingClientRect();return {id:n.id,left:d.left,top:d.top,right:d.right,bottom:d.bottom};});
  return {outer:{width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,innerWidth,innerHeight},
   result:{left:b.left,top:b.top,right:b.right,bottom:b.bottom,width:r.clientWidth,height:r.clientHeight,scrollWidth:r.scrollWidth,scrollHeight:r.scrollHeight,overflowY:getComputedStyle(r).overflowY},frame,dialogs};
 });
 const o=metrics.outer;assert(o.width<=o.innerWidth+2&&o.height<=o.innerHeight+2,name+' outer scroll '+JSON.stringify(metrics));
 const boundary=metrics.frame||{left:0,top:0,right:o.innerWidth,bottom:o.innerHeight};
 for(const d of metrics.dialogs)assert(d.left>=boundary.left-2&&d.top>=boundary.top-2&&d.right<=boundary.right+2&&d.bottom<=boundary.bottom+2,name+' modal clipped '+JSON.stringify(metrics));
 assert(metrics.result.scrollWidth<=metrics.result.width+2,name+' horizontal result scroll');
 return metrics;
}
async function reachable(page,id){
 const element=page.locator('#'+id);await element.scrollIntoViewIfNeeded();
 const state=await element.evaluate(node=>{
  const r=node.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,hit=document.elementFromPoint(x,y),s=getComputedStyle(node);
  return {id:node.id,left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height,
   enabled:!node.disabled,hit:Boolean(hit&&(hit===node||node.contains(hit))),clipped:node.scrollHeight>node.clientHeight+2||node.scrollWidth>node.clientWidth+2,font:s.fontSize};
 });
 assert(state.enabled&&state.hit&&!state.clipped&&state.height>=40,id+' not fully reachable '+JSON.stringify(state));
 return state;
}
async function fixture(view,result){
 // At 320px the capture chooser has its own pre-existing overlap; isolate result layout
 // by submitting at 390px before resizing. This script does not claim capture-page coverage.
 const setup=view.width<390?{width:390,height:844}:{width:view.width,height:view.height};
 const context=await browser.newContext({viewport:setup}),page=await context.newPage();
 page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
 let submitted=0;
 await page.addInitScript(({phone})=>{
  sessionStorage.setItem('eyes-access-mode','screen');if(phone)sessionStorage.setItem('eyes-phone-preview','1');
  window.__speech=[];window.__media=0;window.__recognitions=0;
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{getVoices:()=>[{name:'Synthetic Korean summary voice',lang:'ko-KR',localService:true}],addEventListener(){},removeEventListener(){},resume(){},cancel(){},speak(u){__speech.push(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),10);}}});
  window.SpeechRecognition=class{constructor(){__recognitions++;}start(){throw Error('No microphone requested in summary regression');}abort(){}stop(){}};
  if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{}});
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{__media++;throw new DOMException('Synthetic denied camera','NotAllowedError');}});
  Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{configurable:true,value:async()=>[]});
 },view);
 await context.route('**/*',route=>{
  const req=route.request(),url=new URL(req.url());
  if(!['http:','https:'].includes(url.protocol))return route.continue();
  if(url.origin!==origin.origin){external.push(url.origin+url.pathname);return route.abort();}
  if(!url.pathname.startsWith('/api/'))return route.continue();
  if(url.pathname==='/api/health')return route.fulfill({json:{privacy_mode:'guest_memory_only_v1',allergens,external_ai_enabled:false,offline_demo:true}});
  if(url.pathname==='/api/samples')return route.fulfill({json:[]});
  if(url.pathname==='/api/account/me')return route.fulfill({json:{user:null}});
  if(url.pathname==='/api/guest/end')return route.fulfill({json:{ok:true}});
  if(url.pathname==='/api/analyze'){submitted++;return route.fulfill({json:result});}
  unexpected.push(req.method()+' '+url.pathname);return route.fulfill({status:400,json:{detail:'Unexpected synthetic summary route'}});
 });
 await page.goto(base+'/shop');await page.waitForFunction(()=>window.EyesAccount?.ready&&window.EyesPhonePreview&&window.EyesResultDetails);
 await page.locator('#file-input').setInputFiles(photo);await page.locator('#analyze-button').click();
 await page.waitForFunction(id=>!EyesApp.working&&EyesApp.latest?.analysis_id===id,result.analysis_id);
 await page.setViewportSize({width:view.width,height:view.height});await page.waitForTimeout(150);
 return {context,page,setup,get submitted(){return submitted;}};
}
(async()=>{
 browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  for(const view of viewports)for(const [kind,result] of scenarios){
   const name=kind+'-'+view.width+'x'+view.height,f=await fixture(view,result),p=f.page;
   const record={name,viewport:view,setup_viewport:f.setup,conditions:result.allergen_results.length+result.avoid_results.length,checks:[]};cases.push(record);save();
   const summary=await p.evaluate(()=>EyesResultDetails.summary());
   assert.equal(summary.totalConditions,record.conditions);record.summary=summary;
   const names=[...result.allergen_results.map(x=>x.allergen),...result.avoid_results.map(x=>x.ingredient)];
   const text=await p.locator('#warnings-summary').innerText();for(const value of names)assert(text.includes(value),name+' missing '+value);
   const clipping=await p.locator('#warnings-summary .warning-summary-value').evaluateAll(nodes=>nodes.map(node=>{
    const s=getComputedStyle(node),r=node.getBoundingClientRect(),row=node.closest('li').getBoundingClientRect();
    return {text:node.textContent,lineClamp:s.webkitLineClamp,overflow:s.overflow,textOverflow:s.textOverflow,
     scrollWidth:node.scrollWidth,clientWidth:node.clientWidth,scrollHeight:node.scrollHeight,clientHeight:node.clientHeight,
     contained:r.left>=row.left-1&&r.right<=row.right+1&&r.top>=row.top-1&&r.bottom<=row.bottom+1};
   }));
   for(const c of clipping)assert(c.contained&&c.scrollWidth<=c.clientWidth+2&&c.scrollHeight<=c.clientHeight+2&&['none','0'].includes(c.lineClamp),name+' name clipping '+JSON.stringify(c));
   record.clipping=clipping;record.checks.push('all condition names retained without line clamp, ellipsis or horizontal clipping');
   const notice=await p.locator('#warnings-processing-notice').innerText();assert.equal(notice,result.processing_notice||'');
   if(result.processing_notice)assert(await p.locator('#warnings-processing-notice').isVisible());
   assert.equal(await p.locator('#warning-text').isVisible(),false);assert.equal(await p.locator('#warning-pages').isVisible(),false);
   assert.equal(await p.evaluate(()=>__speech.length),0);record.checks.push('fallback notice preserved; duplicate legacy warning hidden; screen mode stays silent');
   record.initial=await fit(p,name);await p.screenshot({path:path.join(out,name+'-top.png')});await audit(p,name+'-result');
   record.buttons=[];
   for(const id of ['warnings-details-open','speak','stop','full-speech-open','additional-camera','additional-button','top-new-analysis'])record.buttons.push(await reachable(p,id));
   await p.screenshot({path:path.join(out,name+'-actions.png')});await fit(p,name+'-actions');record.checks.push('main actions reachable by mouse without outer scrolling');
   await p.locator('#warnings-details-open').click();await p.locator('#warnings-details-dialog').waitFor();
   const details=await p.locator('#warnings-details-list').innerText();for(const value of names)assert(details.includes(value),name+' missing detail '+value);
   record.details=await fit(p,name+'-details');await p.screenshot({path:path.join(out,name+'-details.png')});await audit(p,name+'-details');
   await reachable(p,'warnings-evidence-open');await p.locator('#warnings-evidence-open').click();await p.locator('#evidence-dialog').waitFor();await fit(p,name+'-evidence');
   const close=p.locator('#evidence-dialog .modal-heading button').filter({hasText:'닫기'});await close.click();
   await p.locator('#view-repeat-guide').click();await p.waitForTimeout(100);
   const spoken=await p.evaluate(()=>__speech.at(-1)||'');assert(spoken.includes(result.product_name));
   record.checks.push('all caution names available in full details; source view and explicit speech work');
   assert.equal(await p.evaluate(()=>__media+__recognitions),0);assert.equal(f.submitted,1);save();await f.context.close();
  }
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(external,[]);
  save({passed:true,new_model_api_calls:0,real_api_requests:0,real_camera_microphone_or_account_used:false,
   scope:'Synthetic API judgments, profiles and speech only. Internal result scrolling is allowed. At 320px the result is prepared at 390px before resize; capture chooser layout is outside this script. These checks do not establish physical-camera, actual audio, medical, screen-reader or blind-user performance.'});
  console.log(JSON.stringify({passed:true,cases:cases.length,audits:audits.length,new_model_api_calls:0,real_api_requests:0}));
 }catch(error){save({error:error.message});throw error;}finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
