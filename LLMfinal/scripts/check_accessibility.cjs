// Automated local audit plus keyboard checks; does not replace TalkBack/users.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules');
const {chromium}=require(path.join(modules,'playwright'));
const root=path.resolve(__dirname,'..'),base='http://127.0.0.1:8765';
const tools=path.join(root,'.local/a11y-tools');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true}),audits=[],checks=[];
 const context=await browser.newContext({viewport:{width:1280,height:900}}),page=await context.newPage();
 const attempts=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;
 async function audit(name){
  await page.addScriptTag({path:path.join(tools,'axe.min.js')});
  const r=await page.evaluate(()=>axe.run());
  const value={name,violations:r.violations,incomplete:r.incomplete,passed_rule_count:r.passes.length};audits.push(value);
  console.log(name,JSON.stringify(r.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)}))));
 }
 try{
  await page.goto(base+'/shop');await page.locator('#allergen-17').waitFor({state:'attached'});
  const supported=(await(await page.request.get(base+'/api/health')).json()).allergens;
  assert.deepEqual(await page.locator('#allergen-options input').evaluateAll(xs=>xs.map(x=>x.value)),supported);checks.push('all server allergens selectable');
  await audit('desktop-initial');
  await page.locator('#file-button').focus();
  const choosing=page.waitForEvent('filechooser');await page.keyboard.press('Enter');
  await(await choosing).setFiles(path.join(root,'data/raw/official_pages/S001.png'));
  assert(await page.locator('#analyze-button').evaluate(el=>el===document.activeElement));checks.push('Enter opens native file chooser and focuses analysis');
  await page.locator('#clear-file').click();
  await page.evaluate(()=>{if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException('Denied','NotAllowedError');};});
  await page.locator('#camera-button').focus();await page.keyboard.press('Space');await page.locator('#camera-dialog').waitFor();const camera=page.waitForEvent('filechooser');await page.locator('#camera-fallback').click();await(await camera).setFiles([]);checks.push('Space opens webcam dialog with native fallback');
  await page.setViewportSize({width:390,height:844});await audit('mobile-collapsed');
  await page.locator('#profile-toggle').focus();await page.keyboard.press('Enter');
  assert.equal(await page.locator('#profile-toggle').getAttribute('aria-expanded'),'true');
  for(const input of await page.locator('#allergen-options input').all())await input.uncheck();
  for(let i=0;i<10;i++)await page.locator('#allergen-'+i).check();
  await page.locator('#allergen-10').click();assert(!(await page.locator('#allergen-10').isChecked()));
  assert((await page.locator('#error').innerText()).includes('10개'));checks.push('mobile keyboard expansion and ten-item limit');
  await audit('mobile-expanded-error');
  await page.reload();await page.locator('#allergen-17').waitFor({state:'attached'});
  await page.locator('#sample-select').selectOption('L002');await page.locator('#sample-button').click();await page.locator('#result').waitFor();
  await page.locator('.evidence-details summary').click();await audit('mobile-result-evidence');
  await page.setViewportSize({width:320,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
  await audit('narrow-320-result');checks.push('320px page has no horizontal overflow');
  await page.screenshot({path:path.join(root,'output/screenshots/accessibility-320.png'),fullPage:true});
  await page.setViewportSize({width:1280,height:900});await page.evaluate(()=>{document.documentElement.style.fontSize='200%';});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));await audit('desktop-200-percent-text');checks.push('200 percent text reflow');
  await page.evaluate(()=>{document.documentElement.style.fontSize='';});await page.locator('#evidence-dialog-close').click();await page.locator('#nav-profile').click();await page.locator('#voice-profile-open').click();await audit('voice-profile-dialog');
  await page.locator('#voice-profile-transcript').fill('우유');await page.locator('#voice-profile-check').click();assert(await page.locator('#voice-profile-apply').isEnabled());await audit('voice-profile-preview');
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:path.join(root,'output/screenshots/profile-voice-mobile.png')});
  assert.equal((await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts,attempts);checks.push('zero paid generation');
 }finally{
  await browser.close();const output={scope:'axe-core default rules on eight local UI states plus keyboard/reflow tests; no TalkBack or real-user validation',
   tool:JSON.parse(fs.readFileSync(path.join(tools,'provenance.json'),'utf8')),audits,checks};
  fs.mkdirSync(path.join(root,'experiments/accessibility'),{recursive:true});fs.writeFileSync(path.join(root,'experiments/accessibility/checks.json'),JSON.stringify(output,null,2));
 }
 assert(audits.length===8);assert(audits.every(x=>x.violations.length===0),'Automated accessibility violations remain');
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
