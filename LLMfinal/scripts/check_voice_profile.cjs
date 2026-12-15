// Pure grammar, mocked speech lifecycle and synthetic UI responses; not a model benchmark.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {parse}=require('../web/profile_voice.js');
const names=['우유','땅콩','밀','대두','달걀','새우','오징어','게','조개류','쇠고기','돼지고기','닭고기','메밀','고등어','복숭아','토마토','호두','잣'];
const initial={allergens:['우유'],avoid_ingredients:[],sugar_limit_g_per_100g:null,explanation_length:'standard'};
const checks=[];function test(name,fn){fn();checks.push(name);}
test('positive list adds without deleting',()=>assert.deepEqual(parse('allergens','땅콩과 계란',initial,names).value,['우유','땅콩','달걀']));
test('buckwheat does not become wheat',()=>assert.deepEqual(parse('allergens','메밀',{...initial,allergens:[]},names).value,['메밀']));
test('unknown material prevents partial application',()=>assert.throws(()=>parse('allergens','우유와 아몬드',initial,names)));
test('negation is never guessed',()=>assert.throws(()=>parse('allergens','우유는 괜찮고 땅콩만',initial,names)));
test('duplicate name is deduplicated',()=>assert.deepEqual(parse('allergens','우유, 우유',initial,names).value,['우유']));
test('registration sentence supported',()=>assert.deepEqual(parse('allergens','땅콩 알레르기가 있어요',initial,names).value,['우유','땅콩']));
test('ten allergen limit preserved',()=>assert.throws(()=>parse('allergens','잣',{...initial,allergens:names.slice(0,10)},names)));
test('single avoid term adds',()=>assert.deepEqual(parse('avoid','카페인',initial,names).value,['카페인']));
test('avoid limit preserved',()=>assert.throws(()=>parse('avoid','카페인',{...initial,avoid_ingredients:['a','b','c','d','e']},names)));
for(const [text,value] of [['십 그램',10],['0그램',0],['2.5그램',2.5],['100그램당 10그램',10],['백그램',100]])test('sugar '+text,()=>assert.equal(parse('sugar',text,initial,names).value,value));
for(const text of ['101그램','-1그램','열그램 정도?','알아서 정해 줘'])test('reject ambiguous sugar '+text,()=>assert.throws(()=>parse('sugar',text,initial,names)));
const modules=process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),{chromium}=require(path.join(modules,'playwright'));
const root=path.resolve(__dirname,'..'),base=process.env.EYES_TEST_URL||'http://127.0.0.1:8765';
const output=path.resolve(root,process.env.EYES_TEST_OUT||'experiments/profile_voice');
const expectedProfile={allergens:['우유','땅콩'],avoid_ingredients:['카페인'],sugar_limit_g_per_100g:10,explanation_length:'short'};
const sampleId='VOICE_UI';
const uiResult={analysis_id:'11111111111111111111111111111111',product_name:'음성 UI 시험 음료',net_quantity:'100g',source_mode:'label',priority:'contains',
 speech:'음성 UI 시험 음료입니다. 등록하신 알레르기 중 우유와 땅콩의 함유 표시가 있습니다. 기피 성분 카페인의 표시가 있습니다. 당류는 100그램당 2.4그램입니다.',
 allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'땅콩',decision:'CONTAINS'}],avoid_results:[{ingredient:'카페인',decision:'FOUND'}],
 sugar:{value_g:2.4,basis:'100그램당'},sugar_comparison:{decision:'WITHIN_LIMIT',value_g_per_100g:2.4,limit_g_per_100g:10,basis_amount_g:100},
 evidence:[],images:[],front_candidates:[],needs_additional_image:false,cache_hit:false,latency_seconds:0,
 source_scope_note:'음성 UI 동작 검사용 합성 응답입니다. 실제 상품 인식이나 모델 성능 평가에 사용하지 않습니다.',narration_version:'synthetic-ui'};
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});let browserChecks=[],passed=false;
 const context=await browser.newContext();
 await context.addInitScript(()=>{
  window.__recognitions=[];window.__spoken=[];window.__speechRequests=[];
  window.addEventListener('eyes-speech-requested',event=>window.__speechRequests.push(event.detail));
  class Recognition {constructor(){window.__recognitions.push(this);}start(){this.started=true;}stop(){}abort(){this.aborted=true;}}
  window.SpeechRecognition=Recognition;window.webkitSpeechRecognition=Recognition;
  window.__emit=text=>{const result=[{transcript:text}];result.isFinal=true;window.__recognitions.at(-1).onresult({results:[result]});};
  window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  Object.defineProperty(window,'speechSynthesis',{value:{cancel(){},getVoices(){return [{lang:'ko-KR'}];},speak(u){window.__spoken.push(u.text);}}});
 });
 const page=await context.newPage();const errors=[],routeErrors=[],submittedProfiles=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/samples',route=>route.fulfill({status:200,json:[{id:sampleId,name:'음성 UI 합성 예시',default_view:'partial',source_type:'synthetic_ui_fixture'}]}));
 await page.route('**/api/analyze-sample',async route=>{
  try{
   assert.equal(route.request().method(),'POST');
   const body=route.request().postDataJSON();
   assert.equal(body.sample_id,sampleId);assert.equal(body.view,'partial');assert.match(body.request_id,/^[0-9a-f]{32}$/);
   assert.deepEqual(body.profile,expectedProfile);submittedProfiles.push(body.profile);
   await route.fulfill({status:200,json:uiResult});
  }catch(error){routeErrors.push(error.message);await route.fulfill({status:422,json:{detail:'Synthetic UI fixture rejected an unexpected profile.'}});}
 });
 const before=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;let after=null;
 assert(Number.isInteger(before));
 async function open(){if(await page.locator('#profile-dialog').isHidden())await page.locator('#nav-profile').click();await page.locator('#voice-profile-open').click();await page.locator('#voice-profile-dialog').waitFor();}
 async function say(text){await page.locator('#voice-profile-start').click();await page.evaluate(t=>window.__emit(t),text);}
 try{
  await page.goto(base+'/shop');await page.locator('#allergen-17').waitFor({state:'attached'});await page.locator('#profile-toggle').click();await open();await say('우유와 땅콩');
  assert(!(await page.locator('input[value="땅콩"]').isChecked()));assert.equal(await page.evaluate(()=>localStorage.getItem('eyes-profile')),null);
  await page.locator('#voice-profile-listen').click();assert((await page.evaluate(()=>window.__spoken.at(-1))).includes('땅콩'));
  await page.locator('#voice-profile-apply').click();assert(await page.locator('input[value="땅콩"]').isChecked());browserChecks.push('mocked speech previews and reads before explicit apply');
  await open();await say('우유는 괜찮고 땅콩만');assert(await page.locator('#voice-profile-apply').isDisabled());assert((await page.locator('#voice-profile-status').innerText()).includes('부정'));browserChecks.push('ambiguous negation cannot apply');await page.locator('#voice-profile-close').click();
  await open();await say('호두');await page.locator('#voice-profile-transcript').fill('잣');assert(await page.locator('#voice-profile-apply').isDisabled());browserChecks.push('editing invalidates preview');await page.locator('#voice-profile-close').click();
  await open();await page.locator('#voice-profile-start').click();await page.evaluate(()=>{window.__stale=window.__recognitions.at(-1);});await page.locator('#voice-profile-close').click();
  await page.evaluate(()=>{const r=[{transcript:'호두'}];r.isFinal=true;window.__stale.onresult({results:[r]});});assert(!(await page.locator('input[value="호두"]').isChecked()));browserChecks.push('cancel ignores late speech and never changes profile');
  await open();await page.locator('#voice-profile-field').selectOption('sugar');await say('십그램');await page.locator('#voice-profile-apply').click();assert(await page.locator('#sugar-enabled').isChecked());assert.equal(await page.locator('#sugar-limit').inputValue(),'10');browserChecks.push('spoken sugar applies without clearing allergens');
  await open();await page.locator('#voice-profile-field').selectOption('avoid');await say('카페인');await page.locator('#voice-profile-apply').click();assert.equal(await page.locator('#avoid').inputValue(),'카페인');browserChecks.push('spoken avoid ingredient adds');
  await page.locator('#profile-tab-voice').click();await page.locator('#explanation-length').selectOption('short');await page.evaluate(()=>EyesAccess.select('voice'));assert.equal(await page.evaluate(()=>EyesAccess.mode),'voice');assert(await page.locator('#auto-voice').isChecked());browserChecks.push('public voice mode enables automatic result speech');const volatile=await page.evaluate(()=>EyesApp.preferences());assert.deepEqual(volatile,{...expectedProfile,auto_voice:true});await page.reload();await page.waitForFunction(()=>EyesAccount.ready);assert.equal(await page.locator('#allergen-options input:checked').count(),0);assert.equal(await page.locator('#explanation-length').inputValue(),'standard');assert.equal(await page.evaluate(()=>localStorage.getItem('eyes-profile')),null);await page.evaluate(v=>EyesApp.applyPreferences(v),volatile);await page.locator('#profile-toggle').click();browserChecks.push('guest voice preferences clear on reload; remaining checks use an explicit in-memory fixture');
  await open();await page.locator('#voice-profile-start').click();await page.evaluate(()=>window.__recognitions.at(-1).onerror({error:'not-allowed'}));assert((await page.locator('#voice-profile-status').innerText()).includes('허용되지'));assert(await page.locator('#voice-profile-start').isEnabled());browserChecks.push('microphone denial has recovery');
  await page.locator('#voice-profile-close').click();await page.evaluate(()=>{window.SpeechRecognition=undefined;window.webkitSpeechRecognition=undefined;});await open();await page.locator('#voice-profile-start').click();assert((await page.locator('#voice-profile-status').innerText()).includes('지원하지'));await page.locator('#voice-profile-field').selectOption('allergens');await page.locator('#voice-profile-transcript').fill('잣');await page.locator('#voice-profile-check').click();assert(await page.locator('#voice-profile-apply').isEnabled());browserChecks.push('unsupported browser keeps editable text fallback');
  await page.locator('#voice-profile-close').click();await page.evaluate(()=>{window.SpeechRecognition=class{constructor(){throw Error('unavailable');}};});await open();await page.locator('#voice-profile-start').click();assert((await page.locator('#voice-profile-status').innerText()).includes('시작하지 못'));browserChecks.push('unavailable constructor does not crash');
  await page.locator('#voice-profile-close').click();await page.evaluate(()=>{window.SpeechRecognition=class{start(){}abort(){window.__timedOut=true;}};const original=window.setTimeout;window.setTimeout=(fn,ms,...args)=>original(fn,ms===20000?1:ms,...args);});await open();await page.locator('#voice-profile-start').click();await page.waitForFunction(()=>document.getElementById('voice-profile-status').textContent.includes('시간이 끝'));assert(await page.evaluate(()=>window.__timedOut));assert(await page.locator('#voice-profile-apply').isDisabled());browserChecks.push('timeout aborts microphone without applying');await page.locator('#voice-profile-close').click();
  await page.locator('#profile-dialog-close').click();await page.locator('.sample-demo summary').click();await page.locator('#sample-select').selectOption(sampleId);const responsePromise=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/analyze-sample');await page.locator('#sample-button').click();const response=await responsePromise;assert.deepEqual(routeErrors,[]);assert.equal(response.status(),200);assert.deepEqual(submittedProfiles,[expectedProfile]);await page.locator('#result').waitFor();
  const speech=await page.evaluate(()=>EyesApp.latest.speech);for(const text of ['카페인','2.4그램'])assert(speech.includes(text));assert.match(speech,/우유.*땅콩.*함유 표시/);const outcomes=await page.evaluate(()=>Object.fromEntries(EyesApp.latest.allergen_results.map(x=>[x.allergen,x.decision])));assert.equal(outcomes['우유'],'CONTAINS');assert.equal(outcomes['땅콩'],'CONTAINS');assert(!speech.includes('상품은'));await page.waitForFunction(()=>window.__speechRequests.some(request=>request.text.includes('카페인')&&request.text.includes('2.4그램')));const requested=await page.evaluate(()=>window.__speechRequests.filter(request=>request.text.includes('카페인')&&request.text.includes('2.4그램')).at(-1).text);assert(requested.startsWith(speech));assert(requested.includes('결과 화면'));const {normalizeText}=require('../web/speech_output.js');assert.equal((await page.evaluate(()=>window.__spoken.at(-1))),normalizeText(requested));browserChecks.push('voice-selected profile is submitted exactly and synthetic UI result reaches automatic grouped speech with result controls');
  await open();await page.locator('#voice-profile-field').selectOption('allergens');await page.locator('#voice-profile-transcript').fill('우유');await page.locator('#voice-profile-check').click();await page.evaluate(()=>window.dispatchEvent(new Event('eyes-account-changing')));assert(await page.locator('#voice-profile-dialog').isHidden());assert.equal(await page.locator('#voice-profile-transcript').inputValue(),'');assert(await page.locator('#voice-profile-apply').isDisabled());browserChecks.push('account change discards pending voice transcript and confirmation');
  assert.deepEqual(errors,[]);after=(await(await page.request.get(base+'/api/health')).json()).budget.generation_attempts;assert.equal(after,before);passed=true;
 }finally{await browser.close();fs.mkdirSync(output,{recursive:true});fs.writeFileSync(path.join(output,'checks.json'),JSON.stringify({passed,scope:'pure grammar, mocked browser speech events and a synthetic UI response; no physical microphone, real recognition accuracy or model performance evaluation',parser_checks:checks,browser_checks:browserChecks,page_errors:errors,fixture_route_errors:routeErrors,submitted_profiles:submittedProfiles,extra_generation_calls:after===null?null:after-before},null,2));}
 console.log(JSON.stringify({parser_checks:checks.length,browser_checks:browserChecks.length,passed:true}));
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
