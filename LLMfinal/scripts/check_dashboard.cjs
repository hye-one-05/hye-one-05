// Responsive layout, new navigation, existing real cache, and no-spend policy.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),base='http://127.0.0.1:8765';
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true}),checks=[],errors=[];
 const context=await browser.newContext({viewport:{width:1440,height:1050}}),page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 const before=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;
 async function reflow(width,height){await page.setViewportSize({width,height});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth),`overflow ${width}`);}
 try{
  const health=await(await page.request.get(base+'/api/health')).json();assert.equal(health.paid_api_enabled,false);
  await page.goto(base+'/shop');await page.locator('#allergen-17').waitFor({state:'attached'});
  assert.equal(await page.locator('.hero,.journey').count(),0);assert(await page.locator('#nav-result').isDisabled());
  await page.locator('#nav-profile').click();assert.equal(await page.locator('#profile-display-name').evaluate(e=>e===document.activeElement),true);await page.locator('#profile-dialog-close').click();
  await page.locator('#nav-capture').click();assert.equal(await page.locator('#workspace').evaluate(e=>e===document.activeElement),true);checks.push('sidebar navigation moves focus to working sections');
  await page.locator('.sidebar-nav .guide-trigger').click();assert(await page.locator('#guide-dialog').isVisible());await page.keyboard.press('Escape');assert(await page.locator('#guide-dialog').isHidden());checks.push('capture guide opens and closes with keyboard');
  await page.locator('#nav-profile').click();await page.locator('#voice-profile-open').click();assert(await page.locator('#voice-profile-dialog').isVisible());await page.locator('#voice-profile-close').click();await page.locator('#profile-dialog-close').click();checks.push('profile dialog opens existing voice input');
  await page.locator('#top-new-analysis').click();await page.reload();await page.locator('#allergen-17').waitFor({state:'attached'});await page.evaluate(()=>window.scrollTo(0,0));
  fs.mkdirSync(path.join(root,'output/screenshots'),{recursive:true});await page.screenshot({path:path.join(root,'output/screenshots/dashboard-desktop.png'),fullPage:true});
  await page.locator('#sample-select').selectOption('L002');await page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'밀');await page.locator('#sample-button').click();await page.locator('#result').waitFor({state:'visible'});
  assert((await page.locator('#speech-text').innerText()).includes('혼입'));
  assert(await page.locator('#nav-result').isEnabled());await page.locator('#nav-result').click();assert.equal(await page.locator('#result').evaluate(e=>e===document.activeElement),true);checks.push('actual cached result and result navigation work');
  await page.locator('#top-new-analysis').click();assert(await page.locator('#result').isHidden());assert(await page.locator('#nav-result').isDisabled());checks.push('new analysis resets result navigation');
  if(health.external_ai_enabled){assert.equal(health.api_mode,'free');checks.push('confirmed free-only mode has no paid tier');}
  else{const response=await page.request.post(base+'/api/analyze',{multipart:{profile:JSON.stringify({allergens:['우유']}),image:{name:'unseen.png',mimeType:'image/png',buffer:fs.readFileSync(path.join(root,'tmp/dashboard-unseen.png'))}}});assert.equal(response.status(),403);checks.push('unconfirmed new input blocked without spending');}
  for(const width of [1280,1024,800,390,320]){await reflow(width,900);checks.push(`no page overflow at ${width}px`);}
  await reflow(390,844);await page.reload();await page.locator('#allergen-17').waitFor({state:'attached'});await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.join(root,'output/screenshots/dashboard-mobile.png'),fullPage:true});
  assert.deepEqual(errors,[]);assert.equal((await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts,before);
 }finally{await browser.close();fs.mkdirSync(path.join(root,'experiments/dashboard_ui'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/dashboard_ui/checks.json'),JSON.stringify({scope:'responsive dashboard and actual cache-only interactions; confirmed Free mode, no paid tier',checks,page_errors:errors,new_generation_calls:0},null,2));}
 console.log(JSON.stringify({passed:true,checks:checks.length}));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
