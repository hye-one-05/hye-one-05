// Capture chooser regression. Media, accounts, speech and analysis are synthetic.
'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'..');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const base=(process.env.EYES_TEST_URL||'http://127.0.0.1:8792').replace(/\/$/,'');
const origin=new URL(base);assert(origin.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(origin.hostname));
const out=path.resolve(process.env.EYES_TEST_OUT||path.join(root,'experiments/local_improvements_20261203/small_photo_view'));
fs.mkdirSync(out,{recursive:true});
const sourceNames=['web/phone_preview.css','web/single_screen.js','web/concise.css','web/style.css','web/app.js'];
const hash=filename=>crypto.createHash('sha256').update(fs.readFileSync(path.join(root,filename))).digest('hex');
const beforeHashes=Object.fromEntries(sourceNames.map(name=>[name,hash(name)]));
const photo={name:'synthetic-small-view.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')};
// Restore only the former layout values in this isolated page, never on disk.
const oldRules=`
html.phone-preview body.single-screen .workspace>.capture{overflow:visible}
html.phone-preview .capture .section-heading{flex-shrink:1}
html.phone-preview body.single-screen .upload-area{flex:1;min-height:0}
html.phone-preview body.single-screen.has-file .selected-file:not([hidden]){display:flex;flex:1;min-height:0;gap:8px;flex-wrap:wrap;margin:16px 0 0;align-items:center}
html.phone-preview .selected-file img{max-height:calc(var(--phone-height) * .22);width:90px;max-width:35%;height:auto}
html.phone-preview .selected-file #analyze-button{grid-column:auto;white-space:nowrap}
`;
const records=[],errors=[],unexpected=[],external=[];let browser;
function save(extra={}){fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({passed:false,base,cases:records,page_errors:errors,unexpected_requests:unexpected,blocked_external_requests:external,source_hashes:beforeHashes,...extra},null,2));}
async function box(page,selector){return page.locator(selector).evaluate((node,selector)=>{
 const r=node.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
 return {selector,left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height,
  hit:hit?.id||hit?.tagName,hit_own:Boolean(hit&&(hit===node||node.contains(hit))),enabled:!node.disabled,
  clientHeight:node.clientHeight,scrollHeight:node.scrollHeight};
},selector);}
async function reachable(page,selector){
 await page.locator(selector).scrollIntoViewIfNeeded();const state=await box(page,selector);
 assert(state.hit_own&&state.enabled&&state.width>=43.5&&state.height>=43.5,'Action not reachable: '+JSON.stringify(state));
 await page.locator(selector).click({trial:true});return state;
}
async function outer(page){return page.evaluate(()=>({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,viewportWidth:innerWidth,viewportHeight:innerHeight}));}
function noOuterScroll(m){assert(m.width<=m.viewportWidth+1&&m.height<=m.viewportHeight+1,'Outer scrolling: '+JSON.stringify(m));}
(async()=>{
 browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  for(const view of [{width:320,height:667},{width:390,height:844}]){
   const context=await browser.newContext({viewport:view}),page=await context.newPage();page.setDefaultTimeout(10000);
   page.on('pageerror',error=>errors.push(error.message));let analyses=0;
   await page.addInitScript(()=>{
    sessionStorage.setItem('eyes-access-mode','screen');sessionStorage.setItem('eyes-phone-preview','1');
    window.__smallPhoto={media:0,recognitions:0,speech:[]};
    window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
    Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{getVoices:()=>[],addEventListener(){},removeEventListener(){},resume(){},cancel(){},speak(u){__smallPhoto.speech.push(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),5);}}});
    window.SpeechRecognition=class{constructor(){__smallPhoto.recognitions++;}start(){throw Error('Physical microphone forbidden');}abort(){}stop(){}};
    if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{value:{},configurable:true});
    Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{__smallPhoto.media++;throw Error('Physical camera forbidden');}});
    navigator.mediaDevices.enumerateDevices=async()=>[];
   });
   const result={analysis_id:'small_photo_virtual_'+view.width,source_mode:'label',priority:'unknown',
    product_name:'화면 동작 검사용 가상 상품',net_quantity:'80g',evidence:[],front_candidates:[],
    images:[{image_id:'small_photo_synthetic',size:[1,1]}],allergen_results:[{allergen:'우유',decision:'UNKNOWN'}],avoid_results:[],
    sugar:null,needs_additional_image:true,requested_region:'원재료·알레르기 표시',catalog_lookup:{status:'not_found'},
    speech:'화면 동작 검사용 가상 응답입니다. 실제 상품을 분석한 결과가 아닙니다.',
    source_scope_note:'가상 응답이며 실제 상품이나 음식 정보를 뜻하지 않습니다.'};
   await context.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(!['http:','https:'].includes(url.protocol))return route.continue();
    if(url.origin!==origin.origin){external.push(url.origin+url.pathname);return route.abort();}
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/health')return route.fulfill({json:{privacy_mode:'guest_memory_only_v1',allergens:['우유','땅콩','밀'],external_ai_enabled:false,offline_demo:true}});
    if(url.pathname==='/api/samples')return route.fulfill({json:[]});
    if(url.pathname==='/api/account/me')return route.fulfill({json:{user:null}});
    if(url.pathname==='/api/guest/end')return route.fulfill({json:{ok:true}});
    if(url.pathname==='/api/analyze'){analyses++;return route.fulfill({json:result});}
    unexpected.push(url.pathname);return route.fulfill({status:400,json:{detail:'Unexpected synthetic capture route'}});
   });
   await page.goto(base+'/shop');await page.waitForFunction(()=>window.EyesAccount?.ready&&window.EyesPhonePreview&&window.EyesResultDetails);
   const record={viewport:view,initial_buttons:[],legacy_css_injected_only_in_isolated_page:true};records.push(record);save();
   for(const selector of ['#camera-button','#file-button'])record.initial_buttons.push(await reachable(page,selector));
   record.initial_outer=await outer(page);noOuterScroll(record.initial_outer);
   const oldStyle=await page.addStyleTag({content:oldRules});
   await page.locator('#file-input').setInputFiles(photo);await page.waitForTimeout(100);
   record.before={button:await box(page,'#analyze-button'),sample_summary:await box(page,'.sample-demo>summary')};
   const oldButton=record.before.button,oldSummary=record.before.sample_summary;
   record.before.overlap_height=Math.max(0,Math.min(oldButton.bottom,oldSummary.bottom)-Math.max(oldButton.top,oldSummary.top));
   record.before.center_occluded=!oldButton.hit_own;
   if(view.width===320)assert(record.before.center_occluded,'Former 320px occlusion did not reproduce: '+JSON.stringify(record.before));
   await page.screenshot({path:path.join(out,view.width+'-before.png')});
   await oldStyle.evaluate(node=>node.remove());
   record.after={button:await reachable(page,'#analyze-button'),sample_summary:await box(page,'.sample-demo>summary')};
   const newButton=record.after.button,newSummary=record.after.sample_summary;
   record.after.overlap_height=Math.max(0,Math.min(newButton.bottom,newSummary.bottom)-Math.max(newButton.top,newSummary.top));
   assert.equal(record.after.overlap_height,0,'Confirm button overlaps the example summary');
   record.after.outer=await outer(page);noOuterScroll(record.after.outer);
   await page.screenshot({path:path.join(out,view.width+'-after.png')});
   await page.locator('#analyze-button').click();
   await page.waitForFunction(id=>!EyesApp.working&&EyesApp.latest?.analysis_id===id,result.analysis_id);
   assert.equal(analyses,1);record.mock_analysis_clicks=analyses;
   record.media_and_speech=await page.evaluate(()=>__smallPhoto);
   assert.equal(record.media_and_speech.media,0);assert.equal(record.media_and_speech.recognitions,0);assert.equal(record.media_and_speech.speech.length,0);
   record.result_outer=await outer(page);noOuterScroll(record.result_outer);save();await context.close();
  }
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(external,[]);
  const hashesAfter=Object.fromEntries(sourceNames.map(name=>[name,hash(name)]));assert.deepEqual(hashesAfter,beforeHashes);
  save({passed:true,source_unchanged:true,source_hashes_after:hashesAfter,new_model_api_calls:0,new_ocr_calls:0,
   real_api_requests:0,real_camera_microphone_or_account_used:false,
   scope_ko:'두 크기의 격리된 headless 브라우저에서 가상 사진·계정·API·음성을 사용했습니다. 기존 CSS는 페이지 내부에만 주입해 겹침을 재현했으며 실제 서비스 소스나 사용자 창은 수정하지 않았습니다. 실제 촬영·음성 청취·스크린리더·시각장애인 사용성 검증이 아닙니다.'});
  console.log(JSON.stringify({passed:true,cases:records.length,legacy_320_occlusion_reproduced:records[0].before.center_occluded,after_buttons:records.map(r=>({viewport:r.viewport,button:r.after.button,overlap_height:r.after.overlap_height,mock_analysis_clicks:r.mock_analysis_clicks})),source_unchanged:true,new_model_api_calls:0,new_ocr_calls:0}));
 }catch(error){save({error:error.message});throw error;}finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
