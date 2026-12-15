// Accessibility-design regression with synthetic accounts, judgments, speech and media.
// Nothing in this harness is evidence of real food recognition or blind-user usability.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'..');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const base=(process.env.EYES_TEST_URL||'http://127.0.0.1:8792').replace(/\/$/,'');
const origin=new URL(base);assert(origin.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(origin.hostname),'Use a loopback test origin.');
const out=path.resolve(process.env.EYES_TEST_OUT||path.join(root,'experiments/accessible_design_20261204'));
fs.mkdirSync(out,{recursive:true});
const allViews=[{width:320,height:667,phone:true},{width:390,height:844,phone:true},{width:1440,height:900,phone:false}];
const widthFilter=process.env.EYES_TEST_WIDTH?Number(process.env.EYES_TEST_WIDTH):null;
if(widthFilter!==null)assert(allViews.some(v=>v.width===widthFilter),'EYES_TEST_WIDTH must be 320, 390, or 1440');
const views=allViews.filter(v=>widthFilter===null||v.width===widthFilter);
const choices=[{contrast:'standard',scale:'100'},{contrast:'high',scale:'100'},{contrast:'high',scale:'200'},{contrast:'standard',scale:'200'}];
const photo={name:'synthetic-accessible-design.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')};
const fictional={analysis_id:'design_virtual_result',source_mode:'label',priority:'contains',
 product_name:'접근성 디자인 검사용 이름이 긴 가상 과자',net_quantity:'80g',evidence:[],front_candidates:[],
 images:[{image_id:'design_synthetic_frame',size:[640,480]}],
 allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'밀',decision:'MAY_CONTAIN'},{allergen:'땅콩',decision:'UNKNOWN'}],
 avoid_results:[{ingredient:'카페인',decision:'UNKNOWN'}],sugar:{value_g:2.4,basis:'100g당'},
 needs_additional_image:true,requested_region:'원재료·알레르기 표시',catalog_lookup:{status:'not_found'},
 next_capture_instruction:'동작 검사용 가상 상품의 뒷면 표시를 보여 주세요.',
 speech:'접근성 디자인 검사용 가상 과자입니다. 화면 검사에 사용하는 우유 함유 표시와 밀 혼입 가능성 가상 응답입니다. 땅콩과 카페인 정보는 확인이 어려우니 주의해 주세요.',
 source_scope_note:'가상 화면 검사 자료이며 실제 상품의 표시정보가 아닙니다.'};
const records=[],checks=[],layouts=[],audits=[],contrasts=[],errors=[],unexpected=[],external=[];
let browser,openerSequence=0,sourceHashes={};
function sha(name){return crypto.createHash('sha256').update(fs.readFileSync(path.join(root,name))).digest('hex');}
function save(extra={}){fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:false,base,cases:records,checks,layouts,audits,contrasts,source_hashes:sourceHashes,page_errors:errors,unexpected_requests:unexpected,blocked_external_requests:external,...extra},null,2));}
function check(name){checks.push(name);save();}
async function fixture(view,mode='screen',entry=false){
 const context=await browser.newContext({viewport:{width:view.width,height:view.height}}),page=await context.newPage();page.setDefaultTimeout(12000);
 page.on('pageerror',error=>errors.push(error.message));let analyses=0,frameChecks=0,hold=false,release=null,nextStatus=200;
 await page.addInitScript(({phone,mode})=>{
  sessionStorage.setItem('eyes-access-mode',mode);if(phone)sessionStorage.setItem('eyes-phone-preview','1');
  window.__design={speech:[],media:[],streams:[],recognitions:0,microphoneStarts:0,trackStops:0};
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{
   getVoices:()=>[{name:'Synthetic design Korean',lang:'ko-KR',localService:true}],addEventListener(){},removeEventListener(){},resume(){},cancel(){},
   speak(u){__design.speech.push(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),10);}}});
  window.SpeechRecognition=class{constructor(){__design.recognitions++;}start(){__design.microphoneStarts++;throw Error('Physical microphone forbidden');}abort(){}stop(){}};
  if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{}});
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async options=>{
   __design.media.push(options);if(options.audio)throw Error('Physical microphone forbidden');
   const canvas=document.createElement('canvas');canvas.width=640;canvas.height=480;const c=canvas.getContext('2d');c.fillStyle='white';c.fillRect(0,0,640,480);c.fillStyle='black';c.fillRect(50,90,540,300);c.fillStyle='white';c.font='28px sans-serif';c.fillText('SYNTHETIC ACCESSIBILITY TEST',65,220);
   const stream=canvas.captureStream(10);for(const t of stream.getTracks()){const stop=t.stop.bind(t);t.stop=()=>{__design.trackStops++;stop();};}__design.streams.push(stream);return stream;
  }});
  Object.defineProperty(navigator.mediaDevices,'enumerateDevices',{configurable:true,value:async()=>[{kind:'videoinput',deviceId:'virtual_design_camera',label:'가상 디자인 검사 카메라'}]});
 },{phone:view.phone,mode});
 await context.route('**/*',async route=>{
  const url=new URL(route.request().url());if(!['http:','https:'].includes(url.protocol))return route.continue();
  if(url.origin!==origin.origin){external.push(url.origin+url.pathname);return route.abort();}
  if(!url.pathname.startsWith('/api/'))return route.continue();
  if(url.pathname==='/api/health')return route.fulfill({json:{privacy_mode:'guest_memory_only_v1',allergens:['우유','대두','밀','땅콩','호두'],external_ai_enabled:false,offline_demo:true}});
  if(url.pathname==='/api/samples')return route.fulfill({json:[]});
  if(url.pathname==='/api/account/me')return route.fulfill({json:{user:null}});
  if(url.pathname==='/api/guest/end'||url.pathname==='/api/account/logout')return route.fulfill({json:{ok:true}});
  if(url.pathname==='/api/camera-check'){frameChecks++;return route.fulfill({json:{ready:false,code:'virtual_hold',message:'가상 촬영 상태를 유지해요.'}});}
  if(url.pathname.startsWith('/api/analysis-progress/'))return route.fulfill({json:{state:'running',message:'가상 분석을 기다리고 있어요.'}});
  if(url.pathname==='/api/analyze'){
   analyses++;if(hold)await new Promise(resolve=>release=resolve);
   return route.fulfill({status:nextStatus,json:nextStatus===200?fictional:{detail:'동작 검사용 가상 연결 오류입니다. 다시 확인해 주세요.'}});
  }
  if(url.pathname==='/api/rephrase')return route.fulfill({json:fictional});
  unexpected.push(route.request().method()+' '+url.pathname);return route.fulfill({status:400,json:{detail:'Unexpected accessible-design fixture route'}});
 });
 await page.goto(base+(entry?'/':'/shop'));
 await page.waitForFunction(entry=>Boolean(document.getElementById('display-settings-open'))&&(entry?Boolean(window.EyesWelcome):Boolean(window.EyesAccount?.ready&&window.EyesApp&&window.EyesPhonePreview)),entry);
 return {context,page,view,get analyses(){return analyses;},get frameChecks(){return frameChecks;},hold(){hold=true;},release(){hold=false;release?.();},failNext(){nextStatus=503;}};
}
async function state(page){return page.evaluate(()=>({profile:window.EyesApp?.profile(),name:document.getElementById('profile-display-name')?.value,analysis:window.EyesApp?.latest?.analysis_id||null,working:Boolean(window.EyesApp?.working),
 stream:document.getElementById('camera-video')?.srcObject?.getTracks().map(t=>({id:t.id,state:t.readyState}))||[],mediaCalls:__design.media.length}));}
async function reachable(page,selector,min=48){
 const node=typeof selector==='string'?page.locator(selector):selector;await node.scrollIntoViewIfNeeded();
 const box=await node.evaluate(n=>{const r=n.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2),clips=[];for(let p=n.parentElement;p;p=p.parentElement){const s=getComputedStyle(p);if(!['auto','scroll','hidden','clip'].includes(s.overflowY))continue;const b=p.getBoundingClientRect();clips.push({id:p.id,class:p.className,top:b.top,bottom:b.bottom,height:b.height,scrollTop:p.scrollTop,scrollHeight:p.scrollHeight,overflowY:s.overflowY});}return {id:n.id,label:n.getAttribute('aria-label')||n.innerText,left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height,hit:Boolean(hit&&(hit===n||n.contains(hit))),hitElement:hit?{id:hit.id,tag:hit.tagName,class:hit.className}:null,scroll_clips:clips,enabled:!n.disabled,scrollWidth:n.scrollWidth,clientWidth:n.clientWidth,scrollHeight:n.scrollHeight,clientHeight:n.clientHeight};});
 if(!box.hit)await page.screenshot({path:path.join(out,'unreachable-'+(box.id||'control')+'.png')});
 assert(box.enabled&&box.hit&&box.width>=min-.5&&box.height>=min-.5,'Target not reachable at '+min+'px: '+JSON.stringify(box));
 assert(box.scrollWidth<=box.clientWidth+2&&box.scrollHeight<=box.clientHeight+2,'Target text clipped: '+JSON.stringify(box));
 await node.click({trial:true});return box;
}
async function layout(page,name,scope){
 const data=await page.evaluate(scope=>{
  const active=scope?document.querySelector(scope):document.activeElement?.closest('dialog[open]');
  const selectors=['#profile-title','#profile-summary','#capture-title','#file-name','#product-name','.warning-summary-label','.warning-summary-value','.warning-summary-note','#warnings-next-step','#warnings-processing-notice'];
  const clipped=[];
  const visible=n=>Boolean(n.getClientRects().length&&!n.closest('[hidden]')&&getComputedStyle(n).visibility!=='hidden');
  for(const n of (active?[...active.querySelectorAll('h1,h2,h3,p,label,button,legend')]:selectors.flatMap(s=>[...document.querySelectorAll(s)]))){
   if(!visible(n)||n.classList.contains('sr-only'))continue;
   const s=getComputedStyle(n),r=n.getBoundingClientRect();
   if(n.scrollWidth>n.clientWidth+2||(s.overflowY==='hidden'&&n.scrollHeight>n.clientHeight+2))clipped.push({id:n.id,text:n.innerText?.slice(0,90),width:r.width,scrollWidth:n.scrollWidth,clientWidth:n.clientWidth,scrollHeight:n.scrollHeight,clientHeight:n.clientHeight,overflowY:s.overflowY});
  }
  const headings=[...(active||document).querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(visible).map(n=>({level:Number(n.tagName[1]),text:n.textContent.trim()}));
  const dialogs=[...document.querySelectorAll('dialog[open]')].map(n=>{const r=n.getBoundingClientRect();return {id:n.id,left:r.left,top:r.top,right:r.right,bottom:r.bottom};});
  const containers=['html','body','.dashboard','.main-shell','main','.app-layout','.workspace','.site-footer'].map(selector=>{const n=document.querySelector(selector);if(!n)return {selector};const r=n.getBoundingClientRect(),s=getComputedStyle(n);return {selector,top:r.top,bottom:r.bottom,height:r.height,clientHeight:n.clientHeight,scrollHeight:n.scrollHeight,overflowY:s.overflowY,position:s.position,display:s.display,cssHeight:s.height,minHeight:s.minHeight,maxHeight:s.maxHeight};});
  return {outer:{width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,innerWidth,innerHeight,scrollY},containers,frame:window.EyesPhonePreview?.active?EyesPhonePreview.rect:null,clipped,headings,dialogs,contrast:document.documentElement.dataset.contrast,scale:document.documentElement.dataset.textScale};
 },scope);
 layouts.push({name,...data});save();
 assert(data.outer.width<=data.outer.innerWidth+2&&data.outer.height<=data.outer.innerHeight+2,name+' outer overflow: '+JSON.stringify(data));
 assert.deepEqual(data.clipped,[],name+' clipped essential text');
 const bound=data.frame||{left:0,top:0,right:data.outer.innerWidth,bottom:data.outer.innerHeight};
 for(const d of data.dialogs)assert(d.left>=bound.left-2&&d.top>=bound.top-2&&d.right<=bound.right+2&&d.bottom<=bound.bottom+2,name+' dialog outside frame: '+JSON.stringify(d));
 for(let i=1;i<data.headings.length;i++)assert(data.headings[i].level<=data.headings[i-1].level+1,name+' heading skipped a level: '+JSON.stringify(data.headings));
 return data;
}
async function audit(page,name){
 if(!await page.evaluate(()=>Boolean(window.axe)))await page.addScriptTag({path:path.join(root,'.local/a11y-tools/axe.min.js')});
 const value=await page.evaluate(()=>axe.run());const issues=value.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary}))}));
 audits.push({name,violations:issues});save();
}
async function contrast(page,name,selectors){
 const ratios=await page.evaluate(selectors=>{
  const rgba=x=>{const n=x.match(/[\d.]+/g)?.map(Number);if(!n||n.length<3)throw Error('Unsupported computed color '+x);return [n[0]/255,n[1]/255,n[2]/255,n[3]??1];};
  const over=(a,b)=>[...a.slice(0,3).map((v,i)=>v*a[3]+b[i]*(1-a[3])),1];
  const luminance=a=>a.slice(0,3).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
  const result=[];for(const selector of selectors)for(const node of document.querySelectorAll(selector)){
   if(!node.getClientRects().length||node.closest('[hidden]'))continue;
   const chain=[];for(let n=node;n;n=n.parentElement)chain.unshift(n);
   let bg=[1,1,1,1],images=[];for(const n of chain){const s=getComputedStyle(n);bg=over(rgba(s.backgroundColor),bg);if(s.backgroundImage!=='none')images.push(s.backgroundImage);}
   const s=getComputedStyle(node),fg=over(rgba(s.color),bg),a=luminance(fg),b=luminance(bg);
   result.push({selector,id:node.id,text:node.textContent.trim().slice(0,90),color:s.color,background:bg.slice(0,3).map(x=>Math.round(x*255)),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05),backgroundImages:images});
  }return result;
 },selectors);
 contrasts.push({name,ratios,target:7});save();assert(ratios.length>0,name+' no core text found');
 return ratios;
}
async function settings(page,choice,{preserve=true}={}){
 const before=await state(page),token='design-opener-'+(++openerSequence);
 const open=await page.evaluate(()=>document.activeElement?.closest('dialog[open]')?.id||null);
 const opener=open?page.locator('#'+open+' [data-display-settings-open]').first():page.locator('#display-settings-open');
 await opener.evaluate((node,token)=>node.dataset.designHarnessOpener=token,token);await reachable(page,opener);await opener.click();
 await page.locator('#display-settings-dialog').waitFor();
 for(const [kind,value] of [['contrast',choice.contrast],['text-scale',choice.scale]]){
  const button=page.locator('#display-settings-dialog [data-'+kind+'-choice="'+value+'"]');await reachable(page,button);await button.click();
  assert.equal(await button.getAttribute('aria-pressed'),'true');
  assert.match((await button.locator('[data-choice-state]').innerText()).trim(),/선택됨/);
  const other=page.locator('#display-settings-dialog [data-'+kind+'-choice]').filter({has:page.locator('[data-choice-state]')});
  assert.equal(await other.evaluateAll(nodes=>nodes.filter(n=>n.getAttribute('aria-pressed')==='true').length),1);
 }
 await page.waitForFunction(({contrast,scale})=>document.documentElement.dataset.contrast===contrast&&document.documentElement.dataset.textScale===scale,choice);
 const fontSize=await page.evaluate(()=>parseFloat(getComputedStyle(document.documentElement).fontSize));
 assert(Math.abs(fontSize-(choice.scale==='200'?32:16))<.5,'Text setting did not apply the real requested rem scale: '+fontSize);
 await layout(page,'settings-'+JSON.stringify(choice),'#display-settings-dialog');
 const live=await page.locator('#display-settings-dialog [role="status"],#display-settings-dialog [aria-live="polite"]').allTextContents();
 assert(live.join(' ').trim(),'Display choices need a textual status announcement');
 await reachable(page,'#display-settings-close');await page.locator('#display-settings-close').click();
 await page.waitForFunction(token=>document.activeElement?.dataset.designHarnessOpener===token,token);
 if(preserve)assert.deepEqual(await state(page),before,'View settings changed profile, analysis or stream state');
 return {choice,root_font_size_px:fontSize,returned_focus:true,status:live};
}
async function screenshot(page,name){await page.screenshot({path:path.join(out,name+'.png')});}
async function readingArea(page,name){
 await page.locator('#product-name').evaluate(node=>node.scrollIntoView({block:'start'}));
 const value=await page.evaluate(()=>{
  const result=document.getElementById('result'),r=result.getBoundingClientRect();let top=Math.max(0,r.top),bottom=Math.min(innerHeight,r.bottom);const clips=[];
  for(let node=result.parentElement;node;node=node.parentElement){const s=getComputedStyle(node);if(!['auto','scroll','hidden','clip'].includes(s.overflowY))continue;const b=node.getBoundingClientRect();top=Math.max(top,b.top);bottom=Math.min(bottom,b.bottom);clips.push({id:node.id,class:node.className,top:b.top,bottom:b.bottom,height:b.height,overflowY:s.overflowY});}
  const frame=window.EyesPhonePreview?.active?EyesPhonePreview.rect:{height:innerHeight};
  const nav=document.querySelector('.sidebar-nav'),toolbar=document.querySelector('.dashboard-topbar');
  return {available_result_height:Math.max(0,bottom-top),frame_height:frame.height,visible_fraction:Math.max(0,bottom-top)/frame.height,
   navigation_position:getComputedStyle(nav).position,toolbar_position:getComputedStyle(toolbar).position,clips};
 });
 await screenshot(page,name+'-reading');return {name,...value};
}
(async()=>{
 browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const names=fs.readdirSync(path.join(root,'web')).filter(n=>/\.(js|css|html)$/.test(n)).sort().map(n=>'web/'+n);
  sourceHashes=Object.fromEntries(names.map(n=>[n,sha(n)]));
  for(const view of views){
   const f=await fixture(view),p=f.page,key=(view.phone?'phone-':'pc-')+view.width,record={view,settings:[],capture:[],result:[],reading_areas:[]};records.push(record);save();
   await p.evaluate(()=>{EyesApp.applyPreferences({allergens:['우유','땅콩','밀'],avoid_ingredients:['카페인'],sugar_limit_g_per_100g:7,explanation_length:'standard',auto_voice:false});document.getElementById('profile-display-name').value='가상 접근성 검사';});
   for(const choice of choices){
    record.settings.push(await settings(p,choice));const name=key+'-capture-'+choice.contrast+'-'+choice.scale;
    await layout(p,name);for(const id of ['#display-settings-open','#camera-button','#file-button','#nav-profile'])record.capture.push(await reachable(p,id));
    await contrast(p,name,['#capture-title','.upload-area>strong','#camera-button','#file-button']);await audit(p,name);await screenshot(p,name);
   }
   await p.locator('#nav-profile').click();await p.locator('#profile-dialog').waitFor();
   await layout(p,key+'-profile-200','#profile-dialog');await reachable(p,'#profile-dialog-close');await audit(p,key+'-profile-200');
   for(const term of ['우유','땅콩','밀'])assert(await p.locator('#allergen-options input[value="'+term+'"]').isChecked());
   record.settings.push(await settings(p,{contrast:'high',scale:'200'}));await p.locator('#profile-dialog-close').click();
   check(key+' profile choices and nested-modal focus survive view changes');

   await p.locator('#file-input').setInputFiles(photo);await reachable(p,'#analyze-button');
   f.hold();await p.locator('#analyze-button').click();await p.waitForFunction(()=>EyesApp.working);
   record.settings.push(await settings(p,{contrast:'standard',scale:'100'}));assert(await p.evaluate(()=>EyesApp.working));assert.equal(f.analyses,1);
   assert.equal(await p.locator('#analysis-stage').getAttribute('role'),'status');assert((await p.locator('#analysis-stage').innerText()).trim());
   await layout(p,key+'-working-status');await audit(p,key+'-working-status');
   f.release();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest?.analysis_id==='design_virtual_result');
   check(key+' pending analysis continues through display changes without an extra request');
   for(const choice of choices){
    record.settings.push(await settings(p,choice));const name=key+'-result-'+choice.contrast+'-'+choice.scale;
    await layout(p,name);for(const id of ['#speak','#stop','#full-speech-open','#additional-camera','#additional-button','#warnings-details-open'])record.result.push(await reachable(p,id));
    const caution=await p.locator('#warnings-panel').innerText();for(const term of ['함유','혼입','우유','밀','땅콩','카페인'])assert(caution.includes(term),name+' missing textual caution '+term);
    await contrast(p,name,['#result-title','#product-name','.warning-summary-label','.warning-summary-value','#speak','#stop']);await audit(p,name);await screenshot(p,name);
    if(choice.scale==='200')record.reading_areas.push(await readingArea(p,name));
   }
   await p.locator('#warnings-details-open').click();await layout(p,key+'-cautions-200','#warnings-details-dialog');await audit(p,key+'-cautions-200');await reachable(p,'#warnings-details-close');await p.locator('#warnings-details-close').click();
   await p.evaluate(()=>EyesCameraQuality.measure=()=>({ready:false,code:'virtual_hold',message:'가상 프레임 유지',gray:new Uint8Array(192*144)}));
   await p.locator('#additional-camera').click();await p.waitForFunction(()=>!document.getElementById('camera-capture').disabled&&document.getElementById('camera-video').srcObject);
   await p.evaluate(()=>window.__expectedDesignStream=document.getElementById('camera-video').srcObject);
   record.settings.push(await settings(p,{contrast:'high',scale:'200'}));
   assert(await p.evaluate(()=>document.getElementById('camera-video').srcObject===__expectedDesignStream&&__expectedDesignStream.getTracks().every(t=>t.readyState==='live')));
   await layout(p,key+'-camera-200','#camera-dialog');for(const id of ['#camera-capture','#camera-auto','#camera-close'])await reachable(p,id);await audit(p,key+'-camera-200');await screenshot(p,key+'-camera-200');
   assert.equal(f.analyses,1);await p.locator('#camera-close').click();assert.equal(await p.evaluate(()=>EyesApp.latest.analysis_id),fictional.analysis_id);
   record.simulated_media=await p.evaluate(()=>({calls:__design.media.length,audioRequested:__design.media.some(x=>x.audio),microphoneStarts:__design.microphoneStarts,trackStops:__design.trackStops}));
   assert.equal(record.simulated_media.calls,1);assert.equal(record.simulated_media.audioRequested,false);assert.equal(record.simulated_media.microphoneStarts,0);
   check(key+' same canvas stream and result survive nested view settings; camera releases on close');
   await f.context.close();

   const entry=await fixture(view,'voice',true),ep=entry.page;
   await settings(ep,{contrast:'high',scale:'200'});await layout(ep,key+'-entry-200');await audit(ep,key+'-entry-200');await screenshot(ep,key+'-entry-200');
   await reachable(ep,'#entry-mode-voice');await ep.locator('#entry-mode-voice').click();
   await layout(ep,key+'-entry-choice-200');await reachable(ep,'#entry-login');
   await ep.locator('#entry-login').click();await ep.locator('#entry-password').fill('SyntheticOnly!NeverRead42');
   await ep.locator('#view-repeat-guide').click();await settings(ep,{contrast:'standard',scale:'200'});
   const spoken=await ep.evaluate(()=>__design.speech.join(' '));assert(!spoken.includes('SyntheticOnly!NeverRead42'),'Password contents were spoken');
   await layout(ep,key+'-login-200');await audit(ep,key+'-login-200');await screenshot(ep,key+'-login-200');
   assert.equal(entry.analyses,0);assert.equal(await ep.evaluate(()=>__design.media.length+__design.microphoneStarts),0);
   check(key+' entry/login keep visible text and never speak a password after view changes');await entry.context.close();
  }
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(external,[]);
  assert.deepEqual(audits.filter(a=>a.violations.length),[],'axe violations across checked views');
  assert.deepEqual(contrasts.flatMap(group=>group.ratios.filter(r=>r.ratio<7-1e-8||r.backgroundImages.length).map(r=>({name:group.name,...r}))),[],'Core text contrast below 7:1 or unsupported gradient backgrounds');
  const hashesAfter=Object.fromEntries(names.map(n=>[n,sha(n)]));assert.deepEqual(hashesAfter,sourceHashes,'Source changed while the browser regression was running');
  const minimumCoreContrast=Math.min(...contrasts.flatMap(group=>group.ratios.map(r=>r.ratio)));
  save({passed:true,new_model_api_calls:0,new_ocr_calls:0,real_api_requests:0,real_camera_microphone_or_account_used:false,
   minimum_core_contrast:minimumCoreContrast,tested_viewports:views,source_unchanged_during_run:true,source_hashes_after:hashesAfter,
   scope_ko:'격리된 headless Chrome에서 기록된 화면 크기·대비 두 가지·글자 100/200%를 검사했습니다. API 판단·계정·음성·canvas 카메라는 모두 가상입니다. 계산한 핵심 글자 대비와 자동 접근성 검사는 WCAG AAA 전체 인증이나 실제 음성 청취·스크린리더·실물 촬영·시각장애인 사용성 검증이 아닙니다.'});
  console.log(JSON.stringify({passed:true,cases:records.length,tested_viewports:views,checks:checks.length,layouts:layouts.length,audits:audits.length,contrast_groups:contrasts.length,minimum_core_contrast:minimumCoreContrast,new_model_api_calls:0,new_ocr_calls:0}));
 }catch(error){save({error:error.message});throw error;}finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
