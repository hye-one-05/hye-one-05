// Actual local browser recording. Silent video, existing extraction cache is shown.
const fs=require('node:fs');const path=require('node:path');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const root=path.resolve(__dirname,'..');
process.env.PLAYWRIGHT_BROWSERS_PATH=process.env.PLAYWRIGHT_BROWSERS_PATH||path.join(root,'.local/browser-tools');
const {chromium}=require(path.join(modules,'playwright'));
(async()=>{
 const out=path.join(root,'output/demo');fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});
 let context;
 try{
  context=await browser.newContext({viewport:{width:1280,height:900},recordVideo:{dir:path.join(root,'tmp/demo-recording'),size:{width:1280,height:900}}});
  const page=await context.newPage();const responses=[];
  page.on('response',async response=>{if(response.url().includes('/api/analyze-sample')){try{const r=await response.json();responses.push({cache_hit:r.cache_hit,priority:r.priority,images:r.images?.length});}catch{}}});
  await page.goto('http://127.0.0.1:8765',{waitUntil:'networkidle'});
  const before=(await(await page.request.get('http://127.0.0.1:8765/api/health')).json()).budget;
  await page.waitForTimeout(2500);
  await page.locator('#sample-select').selectOption('S001');
  await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/analyze-sample')&&r.status()===200),page.locator('#sample-button').click()]);
  await page.locator('#result').evaluate(el=>el.scrollIntoView({block:'start'}));await page.waitForTimeout(4500);
  await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/analyze-sample')&&r.status()===200),page.locator('#sample-more').click()]);
  await page.locator('#result').evaluate(el=>el.scrollIntoView({block:'start'}));await page.waitForTimeout(4000);
  await page.locator('.evidence-details summary').click();
  await page.locator('#evidence-list').scrollIntoViewIfNeeded();await page.waitForTimeout(4000);
  await page.locator('.evidence-item').filter({hasText:'“우유”'}).getByRole('button').click();
  await page.locator('#evidence-canvas').waitFor({state:'visible'});
  await page.locator('#evidence-canvas').scrollIntoViewIfNeeded();await page.waitForTimeout(4000);
  await page.locator('.evidence-details summary').click();
  await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/rephrase')&&r.status()===200),page.evaluate(material=>{EyesApp.applyPreferences({allergens:[material],sugar_limit_g_per_100g:material==='밀'?10:null});changedProfile();},'땅콩')]);
  await page.locator('#result').evaluate(el=>el.scrollIntoView({block:'start'}));await page.waitForTimeout(4500);
  const after=(await(await page.request.get('http://127.0.0.1:8765/api/health')).json()).budget;
  const video=page.video();await context.close();context=null;
  const target=path.join(out,'EYES_실제브라우저_무음시연.webm');await video.saveAs(target);
  fs.writeFileSync(path.join(out,'recording_metadata.json'),JSON.stringify({scope:'actual local browser screen recording, silent, development sample S001, cached extraction',viewport:[1280,900],responses,before_generation_attempts:before.generation_attempts,after_generation_attempts:after.generation_attempts,extra_model_attempts:after.generation_attempts-before.generation_attempts,file:path.relative(root,target)},null,2));
  console.log(JSON.stringify({file:target,extra_model_attempts:after.generation_attempts-before.generation_attempts}));
 }finally{if(context)await context.close();await browser.close();}
})().catch(error=>{console.error(error.message);process.exitCode=1;});
