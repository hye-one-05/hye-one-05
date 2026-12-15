// Local markup and native dialog behavior only. No server, device, or account access.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const project=path.resolve(__dirname,'..'),checks=[];
const markup=name=>fs.readFileSync(path.join(project,'web',name),'utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/<link\b[^>]*>/gi,'').replace('</head>','<style>[hidden]{display:none!important}</style></head>');
const result={source_mode:'label',product_name:'검사용 상품',allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'땅콩',decision:'MAY_CONTAIN'},{allergen:'밀',decision:'UNKNOWN'},{allergen:'대두',decision:'NOT_DECLARED_IN_READ_LABEL'}],avoid_results:[{ingredient:'카페인',decision:'FOUND'}],needs_additional_image:true,requested_region:'원재료·알레르기 표시'};
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage();await page.route('**/*',route=>route.fulfill({status:204,body:''}));
  await page.setContent(markup('index.html'));
  assert.equal(await page.locator('#product-name').evaluate(node=>node.tagName),'H3');
  assert.equal(await page.locator('#result').getAttribute('aria-describedby'),'product-name speech-text');checks.push('Product identity is a heading and part of the focused result description.');
  assert.equal(await page.locator('#file-preview').getAttribute('alt'),'선택한 상품 사진');
  assert.equal(await page.getByRole('button',{name:'선택한 상품 사진 취소'}).count(),0); // hidden with its unselected photo
  for(const id of ['file-input','camera-input','additional-input'])assert((await page.locator('#'+id).getAttribute('aria-label')).length>0);
  assert.equal(await page.locator('#selected-file').getAttribute('role'),'group');checks.push('Photo controls have purpose labels, and the photo has a content-oriented alternative.');
  for(const svg of await page.locator('svg').all()){assert.equal(await svg.getAttribute('aria-hidden'),'true');assert.equal(await svg.getAttribute('focusable'),'false');}
  assert.equal(await page.locator('.brand img').getAttribute('alt'),'');
  for(const node of await page.locator('.eyebrow,.step-number,.step-kicker').all())assert.equal(await node.getAttribute('aria-hidden'),'true');checks.push('Decorative graphics and duplicated visual captions are excluded from the reading order.');
  assert.equal(await page.locator('#busy').getAttribute('aria-labelledby'),'analysis-stage');assert.equal(await page.locator('#busy').getAttribute('aria-describedby'),'analysis-wait-note');
  assert.equal(await page.locator('#voice-profile-field').getAttribute('aria-describedby'),'voice-profile-example');assert.equal(await page.locator('#sugar-limit').getAttribute('aria-describedby'),'sugar-limit-unit');checks.push('Progress, spoken input examples, and numeric units are associated with their controls.');
  await page.evaluate(()=>{window.__stops=0;window.EyesApp={stopSpeaking(){window.__stops++;}};});
  await page.addScriptTag({path:path.join(project,'web/result_details.js')});
  await page.evaluate(value=>{window.dispatchEvent(new Event('eyes-ready'));document.getElementById('result').hidden=false;document.getElementById('product-name').textContent=value.product_name;window.EyesResultDetails.render(value);},result);
  assert.equal(await page.getByRole('heading',{name:'검사용 상품',level:3}).count(),1);
  assert.deepEqual(await page.locator('#warnings-summary>li').evaluateAll(rows=>rows.map(row=>row.dataset.warningKind)),['CONTAINS','MAY_CONTAIN','UNKNOWN','NOT_DECLARED_IN_READ_LABEL','FOUND']);
  assert.match(await page.locator('#warnings-summary').innerText(),/함유 표시 1개/);assert.equal(await page.locator('#warning-pages').isVisible(),false);checks.push('All caution states retain textual labels and counts in a logical sequence.');
  await page.locator('#warnings-details-open').click();await page.waitForFunction(()=>document.activeElement.id==='warnings-details-title');
  const dialog=page.getByRole('dialog',{name:'주의사항 전체'});assert(await dialog.isVisible());assert.equal(await dialog.getAttribute('aria-describedby'),'warnings-details-scope');
  assert.match(await page.getByRole('list',{name:'개인별 주의사항 상세'}).innerText(),/땅콩.*혼입/);
  await page.getByRole('button',{name:'주의사항 전체 닫기'}).click();await page.waitForFunction(()=>document.activeElement.id==='warnings-details-open');checks.push('The full caution dialog starts at its title and returns focus to its opener.');
  await page.locator('#warnings-details-open').click();
  await page.evaluate(value=>window.EyesResultDetails.render(value),result);await page.waitForFunction(()=>document.activeElement.id==='result');checks.push('Replacing a result closes old detail content and focuses the updated result.');
  await page.evaluate(()=>{const dialog=document.createElement('dialog');dialog.id='evidence-dialog';dialog.setAttribute('aria-label','확인한 근거');dialog.innerHTML='<button type="button">근거 닫기</button>';document.body.append(dialog);});
  await page.locator('#warnings-details-open').click();const stops=await page.evaluate(()=>window.__stops);
  await page.locator('#warnings-evidence-open').click();await page.waitForTimeout(40);assert(await page.getByRole('dialog',{name:'확인한 근거'}).isVisible());assert.equal(await page.evaluate(()=>window.__stops),stops);checks.push('Opening evidence from cautions does not cancel the newly opened dialog audio.');
  await page.evaluate(()=>document.getElementById('evidence-dialog').close());await page.locator('#warnings-details-open').click();
  await page.evaluate(()=>{document.getElementById('result').hidden=true;window.dispatchEvent(new Event('eyes-reset'));});await page.waitForFunction(()=>document.activeElement.id==='workspace');assert.equal(await page.locator('#warnings-details-dialog').isVisible(),false);checks.push('A reset closes obsolete cautions and returns to product capture.');
  await page.setContent(markup('welcome.html'));assert.equal(await page.getByRole('main',{name:'EYES 이용 방법 선택'}).count(),1);
  assert.equal(await page.getByRole('button',{name:/음성 중심으로 이용/}).count(),1);assert.equal(await page.getByRole('button',{name:/화면 중심으로 이용/}).count(),1);
  await page.locator('#entry-mode').evaluate(node=>node.hidden=true);await page.locator('#entry-auth').evaluate(node=>node.hidden=false);
  assert.equal(await page.getByRole('button',{name:'이용 방법 다시 선택',exact:true}).count(),1);assert.equal(await page.locator('#entry-password').getAttribute('type'),'password');checks.push('Welcome choices keep explicit names and decorative arrows out of the reading name.');
  console.log(JSON.stringify({passed:true,checks:checks.length,new_model_api_calls:0,scope:'Headless local markup and native focus behavior only; no server, account, camera, microphone, or real speech.'}));
 }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
