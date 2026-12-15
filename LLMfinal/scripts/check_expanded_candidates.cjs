// Actual long public catalog names in UI-only fixtures; no recognition or user writes.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const rt='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies';
const {chromium}=require(rt+'/node/node_modules/playwright');
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8784';
const out=path.join(root,'experiments/front_development_20261201/ui/expanded_candidates');fs.mkdirSync(out,{recursive:true});
const data=JSON.parse(fs.readFileSync(path.join(root,'experiments/front_evaluation_20261201_v2/dataset.json'),'utf8'));
const catalog=JSON.parse(fs.readFileSync(path.join(root,'data/products/haccp_verified.json'),'utf8'));
const names=data.cases.filter(x=>x.split==='new_development').sort((a,b)=>b.name.length-a.name.length).slice(0,5);
const candidates=names.map((x,i)=>({id:'fixture-'+i,name:x.name,quantity:x.quantity,manufacturer:catalog.find(p=>p.id===x.product_id).manufacturer}));
const pending={analysis_id:'long-ui-only',source_mode:'capture_request',priority:'unknown',product_name:null,images:[],evidence:[],allergen_results:[{allergen:'우유',decision:'UNKNOWN'}],front_candidates:candidates,needs_additional_image:true,catalog_lookup:{status:'identity_incomplete'},speech:'시험용 상품 후보입니다. 이름과 용량을 확인해 주세요.'};
(async()=>{let browser;const checks=[],errors=[];try{
 browser=await chromium.launch({channel:'chrome',headless:true});const p=await browser.newPage({viewport:{width:1440,height:810}});p.on('pageerror',e=>errors.push(e.message));
 await p.addInitScript(()=>{sessionStorage.setItem('eyes-access-mode','screen');speechSynthesis.speak=()=>{};speechSynthesis.cancel=()=>{};});
 await p.route('**/api/**',async r=>{const u=new URL(r.request().url());if(u.pathname==='/api/analyze')return r.fulfill({json:pending});if(r.request().method()==='POST')return r.fulfill({json:{ok:true}});return r.continue();});
 await p.goto(base+'/shop');await p.waitForFunction(()=>window.EyesAccount?.ready&&document.body.classList.contains('single-screen'));
 await p.evaluate(()=>{EyesApp.applyPreferences({allergens:['우유'],avoid_ingredients:[],auto_voice:false});EyesCamera.open=()=>{};});
 await p.locator('#file-input').setInputFiles({name:'fixture.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1sAAAAASUVORK5CYII=','base64')});
 await p.locator('#analyze-button').click();await p.waitForFunction(()=>!EyesApp.working&&EyesApp.latest);
 await p.locator('#front-candidates-dialog').waitFor({state:'visible'});
 assert.equal(await p.locator('#front-candidates-list button').count(),5);checks.push('five full public candidate names are retained');
 for(const size of [{width:1440,height:810},{width:390,height:844},{width:320,height:667}]){
  await p.setViewportSize(size);
  assert(await p.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1&&document.documentElement.scrollWidth<=innerWidth+1));
  for(let i=0;i<5;i++){
   const button=p.locator('#front-candidates-list button').nth(i);assert((await button.innerText()).includes(candidates[i].name));
   await button.focus();await button.scrollIntoViewIfNeeded();const box=await button.boundingBox();assert(box&&box.y>=0&&box.y+box.height<=size.height);
   assert(await button.evaluate(e=>e.contains(document.elementFromPoint(e.getBoundingClientRect().x+10,e.getBoundingClientRect().y+10))));
  }
  await p.screenshot({path:path.join(out,`candidates-${size.width}.png`)});checks.push(`all five long-name options remain readable and keyboard-reachable at ${size.width}px`);
 }
 await p.keyboard.press('Escape');assert(await p.locator('#front-candidates-dialog').isHidden());checks.push('Escape closes the candidate modal without confirming a product');
 assert.deepEqual(errors,[]);const report={passed:true,checks,page_errors:errors,new_api_calls:0,scope:'Synthetic API fixtures with public catalog text. Modal content can scroll while the main page stays in one viewport. No real camera, microphone, food claims or user changes.'};
 fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:true,checks:checks.length,new_api_calls:0}));
}finally{await browser?.close();}})().catch(e=>{console.error(e.stack);process.exitCode=1;});
