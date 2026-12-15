// Isolated keyboard/TTS fixtures. No real account, camera, microphone or model calls.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const rt='C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies';
const {chromium}=require(rt+'/node/node_modules/playwright');
const root=path.resolve(__dirname,'..'),launch=JSON.parse(fs.readFileSync(path.join(root,'experiments/laptop_service/launch.json'),'utf8'));
const base=process.env.EYES_TEST_URL||launch.url,out=path.resolve(process.env.EYES_TEST_OUT||path.join(root,'experiments/welcome_voice_20261203'));
fs.mkdirSync(out,{recursive:true});
const checks=[],audits=[],errors=[],fixtureReports=[];let browser;
const secret='Fixture-password-123!';

async function fixture(){
 const context=await browser.newContext({viewport:{width:1440,height:810}}),page=await context.newPage();
 const calls={login:0,register:0,logout:0},report={spoken:[],hardware:0};fixtureReports.push(report);
 await page.exposeFunction('recordWelcomeSpeech',text=>report.spoken.push(text));
 await page.exposeFunction('recordWelcomeHardware',()=>report.hardware++);
 await page.addInitScript(()=>{
  window.__spoken=[];window.__stops=0;window.__hardware=0;
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  speechSynthesis.getVoices=()=>[{name:'Fixture Korean',lang:'ko-KR',localService:true}];
  speechSynthesis.speak=u=>{window.__spoken.push(u.text);window.recordWelcomeSpeech(u.text);u.onstart?.();setTimeout(()=>u.onend?.(),1);};
  speechSynthesis.cancel=()=>{window.__stops++;};
  if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{window.__hardware++;window.recordWelcomeHardware();throw Error('Hardware forbidden in welcome fixture');}});
 });
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',route=>{
  const endpoint=new URL(route.request().url()).pathname;
  if(endpoint==='/api/account/me')return route.fulfill({json:{user:null}});
  if(endpoint==='/api/account/login'){
   calls.login++;return calls.login===1?route.fulfill({status:401,json:{detail:'아이디 또는 비밀번호를 확인해 주세요.'}}):route.fulfill({json:{user:{id:'fixture-user'}}});
  }
  if(endpoint==='/api/account/register'){calls.register++;return route.fulfill({json:{user:{id:'fixture-new'}}});}
  if(endpoint==='/api/account/logout'){calls.logout++;return route.fulfill({json:{ok:true}});}
  return route.fulfill({status:403,json:{detail:'Fixture blocked an unexpected endpoint.'}});
 });
 await page.route('**/shop?*',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html lang="ko"><title>Fixture destination</title><h1 id="fixture-destination">Fixture destination only</h1></html>'}));
 await page.goto(base);await page.locator('#entry-mode-voice').waitFor();
 await page.waitForFunction(()=>document.activeElement?.id==='entry-mode-voice');
 return {context,page,calls};
}

async function spoken(page){return page.evaluate(()=>window.__spoken.slice());}
async function focusIs(page,id){assert.equal(await page.evaluate(()=>document.activeElement?.id),id);}
async function fit(page){assert(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight&&document.documentElement.scrollWidth<=innerWidth));}
async function audit(page,name){
 const axe=path.join(root,'.local/a11y-tools/axe.min.js');if(!fs.existsSync(axe))return;
 await page.addScriptTag({path:axe});const result=await page.evaluate(()=>axe.run());
 audits.push({name,violations:result.violations.map(v=>v.id)});assert.deepEqual(audits.at(-1).violations,[]);
}

(async()=>{
 const before=await(await fetch(base+'/api/health')).json();
 try{
  browser=await chromium.launch({channel:'chrome',headless:true});
  {
   const {context,page:p,calls}=await fixture();
   assert.equal((await spoken(p)).length,0);await fit(p);await audit(p,'first-choice');
   await p.keyboard.press('Enter');await focusIs(p,'entry-guest');
   assert((await spoken(p)).at(-1).includes('프로필과 사진은 저장하지 않아요'));
   assert((await spoken(p)).at(-1).includes('시프트와 탭'));
   checks.push('First focused button starts voice only after Enter, then describes storage and keyboard controls');
   await p.keyboard.press('Tab');await focusIs(p,'entry-login');
   await p.keyboard.press('Enter');await p.locator('#entry-auth').waitFor();await focusIs(p,'entry-username');
   assert((await spoken(p)).at(-1).includes('아이디 입력칸'));
   await p.keyboard.press('Enter');assert((await p.locator('#entry-status').textContent()).includes('아이디'));await focusIs(p,'entry-username');
   await p.keyboard.type('fixture_user');await p.keyboard.press('Tab');await focusIs(p,'entry-password');
   await p.keyboard.type(secret);await p.keyboard.press('Alt+Shift+H');
   const help=(await spoken(p)).at(-1);assert(help.includes('로그인 화면')&&help.includes('비밀번호'));
   assert(!help.includes(secret));await focusIs(p,'entry-password');
   await p.keyboard.press('Alt+Shift+S');const count=(await spoken(p)).length;
   assert((await p.locator('#entry-audio-status').textContent()).includes('멈췄어요'));
   await p.keyboard.press('Alt+Shift+R');assert.equal((await spoken(p)).length,count+1);assert.equal((await spoken(p)).at(-1),help);
   checks.push('Help/repeat/stop shortcuts work during password entry without speaking its value or moving focus');
   await p.keyboard.press('Tab');await focusIs(p,'entry-submit');await p.keyboard.press('Enter');
   await p.waitForFunction(()=>document.getElementById('entry-password').getAttribute('aria-invalid')==='true');
   await focusIs(p,'entry-password');assert.equal(await p.locator('#entry-password').inputValue(),'');
   assert((await spoken(p)).at(-1).includes('다시 입력'));
   await p.keyboard.type(secret);await p.keyboard.press('Tab');await p.keyboard.press('Enter');
   await p.locator('#fixture-destination').waitFor();assert(p.url().endsWith('/shop?resume=1'));assert.equal(calls.login,2);
   checks.push('Keyboard-only login error recovery clears credentials, returns password focus, then reaches the mocked next screen');
   await context.close();
  }
  {
   const {context,page:p}=await fixture();
   await p.keyboard.press('Tab');await focusIs(p,'entry-mode-screen');await p.keyboard.press('Enter');
   assert.equal((await spoken(p)).length,0);await p.keyboard.press('Alt+Shift+H');assert((await spoken(p)).at(-1).includes('이용 방법 선택 화면'));
   const count=(await spoken(p)).length;await p.keyboard.press('Tab');assert.equal((await spoken(p)).length,count);
   await p.setViewportSize({width:320,height:667});await fit(p);await audit(p,'screen-mode-mobile');
   checks.push('Screen mode remains silent automatically and reads only an explicitly requested shortcut');
   await context.close();
  }
  {
   const {context,page:p,calls}=await fixture();await p.keyboard.press('Enter');await p.keyboard.press('Enter');
   await p.locator('#fixture-destination').waitFor();assert(p.url().endsWith('/shop?guest=1'));assert.equal(calls.logout,1);assert.equal(calls.login,0);
   checks.push('Guest flow can continue from the first voice choice with Enter only, using mocked logout and navigation');
   await context.close();
  }
  {
   const {context,page:p,calls}=await fixture();await p.keyboard.press('Enter');await p.keyboard.press('Tab');await p.keyboard.press('Enter');await focusIs(p,'entry-username');
   for(let i=0;i<3;i++)await p.keyboard.press('Tab');await focusIs(p,'entry-register');await p.keyboard.press('Enter');await focusIs(p,'entry-username');
   await p.keyboard.type('fixture_new');await p.keyboard.press('Tab');await p.keyboard.type('Fixture');await p.keyboard.press('Tab');await p.keyboard.type(secret);await p.keyboard.press('Tab');await p.keyboard.type('different-value');await p.keyboard.press('Tab');await p.keyboard.press('Enter');
   await focusIs(p,'entry-confirm');assert.equal(calls.register,0);assert((await spoken(p)).at(-1).includes('두 비밀번호가 달라요'));
   await p.keyboard.press('Control+A');await p.keyboard.type(secret);await p.keyboard.press('Tab');await p.keyboard.press('Enter');
   await p.locator('#fixture-destination').waitFor();assert.equal(calls.register,1);
   checks.push('Keyboard-only registration mismatch returns to confirmation before any mocked registration request');
   await context.close();
  }
  const after=await(await fetch(base+'/api/health')).json();assert.equal(after.budget.generation_attempts,before.budget.generation_attempts);assert.deepEqual(errors,[]);
  assert(fixtureReports.every(r=>r.hardware===0));assert(fixtureReports.every(r=>r.spoken.every(text=>!text.includes(secret)&&!text.includes('different-value'))));
  const result={passed:true,checks,audits,page_errors:errors,new_model_api_calls:0,scope:'Isolated mocked account endpoints, simulated Korean TTS and blocked camera/microphone. This is keyboard and DOM regression testing, not actual voice audibility or blind-user usability validation.'};
  fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({passed:true,checks:checks.length,audits:audits.length,new_model_api_calls:0}));
 }finally{await browser?.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
