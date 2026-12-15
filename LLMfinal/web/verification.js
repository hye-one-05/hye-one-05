'use strict';
const el=id=>document.getElementById(id),targets=['우유','땅콩','밀'];
let manifest=null,selected=null,assisted=false,assistanceId=null,checks=new Set(),draftTimer=null,draftPending=Promise.resolve(),sequence=0,restoring=false,saving=false;
const clientId=crypto.randomUUID().replaceAll('-',''),remember={name:'',developer:''};
const statuses=[['','선택해 주세요'],['CONTAINS','함유 표시 또는 관련 원재료 확인'],['MAY_CONTAIN','혼입 가능성 주의문구 확인'],['UNKNOWN','표시를 확인하지 못함'],['UNSCORABLE','판독이 모호해 채점 제외']];
const statusText={CONTAINS:'함유 표시 또는 관련 원재료가 보임',MAY_CONTAIN:'혼입 가능성 주의문구가 보임',UNKNOWN:'사진에서 관련 표시를 확인하지 못함',UNSCORABLE:'읽기 어려워 채점에서 제외'};
const physicalLabels={front_match:'상품 앞면으로 찾은 제품명·맛·용량이 실물과 맞는가',label_reading:'실제 원재료·알레르기 표시를 읽고 근거와 맞게 안내하는가',retake_guidance:'어둡거나 잘린 촬영에서 행동 가능한 재촬영 안내가 나오는가',spoken_audio:'한국어 음성이 실제로 들리고 중지·다시 듣기가 되는가',keyboard:'마우스 없이 촬영·프로필·결과·닫기 조작이 가능한가',screen_reader:'스크린리더로 버튼 이름·결과·촬영 안내를 확인할 수 있는가'};
function selectNode(id,options){const s=document.createElement('select');s.id=id;s.required=true;for(const [value,text] of options){const o=document.createElement('option');o.value=value;o.textContent=text;s.append(o);}return s;}
function labelNode(id,text){const l=document.createElement('label');l.htmlFor=id;l.textContent=text;return l;}
targets.forEach((target,i)=>{const group=document.createElement('fieldset'),legend=document.createElement('legend');legend.textContent=target;const select=selectNode('allergy-'+i,statuses),quote=document.createElement('textarea');quote.id='quote-'+i;quote.maxLength=1000;select.onchange=()=>{quote.required=['CONTAINS','MAY_CONTAIN'].includes(select.value);};group.append(legend,labelNode(select.id,'표시 확인 상태'),select,labelNode(quote.id,'사진에 보이는 근거 문구 (함유/혼입이면 필수)'),quote);el('allergen-reviews').append(group);});
for(const [key,text] of Object.entries(physicalLabels)){const s=selectNode('physical-'+key,[['not_run','아직 수행하지 않음'],['passed','직접 확인 — 통과'],['failed','직접 확인 — 실패'],['not_applicable','이 상황에 해당하지 않음']]);el('physical-checks').append(labelNode(s.id,text),s);}
function sugarVisibility(){const visible=el('sugar-status').value==='VERIFIED';el('sugar-values').hidden=!visible;for(const id of ['sugar-value','sugar-basis','sugar-quote'])el(id).required=visible;}
el('sugar-status').onchange=sugarVisibility;
async function request(url,options){const response=await fetch(url,options);let data;try{data=await response.json();}catch{throw Error('서버 응답을 읽지 못했어요. 입력 내용은 유지됩니다.');}if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'입력 항목과 근거 문구를 확인해 주세요.');return data;}
function showStatus(id,message,error=false){const n=el(id);n.textContent=message;n.classList.toggle('error',error);n.focus();}
function progress(){const count=manifest.samples.filter(x=>x.review).length;el('review-progress').textContent=count+'/10종 정답 저장 완료 · 실물 기록 '+manifest.physical_records+'건';el('rescore-button').disabled=count!==manifest.samples.length;}
async function showAIReview(){
 const result=await request('/api/verification/ai-evaluation');if(!result.methods)return;
 el('ai-review-section').hidden=false;el('ai-review-status').textContent=result.ai_reviewed_products+'종 AI 검수 · 새 AI API 호출 '+result.new_gemini_calls+'회. '+result.scope;
 if(result.cached_response_reprocessing&&result.previous_methods?.EYES_DB){const before=result.previous_methods.EYES_DB,after=result.methods.EYES_DB;el('ai-review-status').textContent+=' EYES 알레르기 표시 전달: 보완 전 '+before.known_positive_recalled+'/'+before.known_positive_total+' → 보완 후 '+after.known_positive_recalled+'/'+after.known_positive_total+'.';}
 const table=document.createElement('table'),caption=document.createElement('caption');caption.textContent='사진에 확인된 정보의 전달 결과 · AI 검수 기준';table.append(caption);const tr=document.createElement('tr');
 for(const text of ['방식','함유·혼입 정보 전달','당류 값·기준량 전달']){const th=document.createElement('th');th.scope='col';th.textContent=text;tr.append(th);}const head=document.createElement('thead');head.append(tr);table.append(head);const body=document.createElement('tbody');
 const labels={VLM_ONLY:'VLM 단독',EVIDENCE_NO_DB:'근거 검증',EYES_DB:'DB 포함 EYES'};
 for(const [method,s] of Object.entries(result.methods)){const row=document.createElement('tr'),th=document.createElement('th');th.scope='row';th.textContent=labels[method]||method;row.append(th);for(const [n,d] of [[s.known_positive_recalled,s.known_positive_total],[s.known_sugar_recalled,s.known_sugar_total]]){const td=document.createElement('td');td.textContent=d?n+'/'+d:'확인된 항목 없음';row.append(td);}body.append(row);}table.append(body);el('ai-review-results').replaceChildren(table);
}
function busyEditor(value){el('reference-form').querySelectorAll('input,select,textarea,button').forEach(n=>n.disabled=value);el('review-sample').disabled=value;el('assist-start').disabled=value;if(!value){setMode();el('assist-start').disabled=!selected.image_available;el('reference-save').disabled=!selected.image_available;}}
function rawFields(){return {reviewer_name:el('reviewer-name').value,prior_outputs_seen:el('outputs-seen').value,involved_in_development:el('developer-involved').value,product_name:el('review-product-name').value,net_quantity:el('review-quantity').value,notes:el('review-notes').value,review_mode:assisted?'assisted':'manual',assistance_id:assistanceId,allergens:targets.map((allergen,i)=>({allergen,decision:el('allergy-'+i).value,quote:el('quote-'+i).value})),sugar:{status:el('sugar-status').value,value_g:el('sugar-value').value,basis:el('sugar-basis').value,quote:el('sugar-quote').value}};}
function fillFields(data,onlyEmpty=false){
 const map={reviewer_name:'reviewer-name',prior_outputs_seen:'outputs-seen',involved_in_development:'developer-involved',product_name:'review-product-name',net_quantity:'review-quantity',notes:'review-notes'};
 for(const [key,id] of Object.entries(map))if(data[key]!=null&&(!onlyEmpty||!el(id).value))el(id).value=String(data[key]);
 for(const [i,a] of targets.entries()){const item=data.allergens?.find(x=>x.allergen===a);if(item&&(!onlyEmpty||!el('allergy-'+i).value)){el('allergy-'+i).value=item.decision;el('quote-'+i).value=item.quote||'';}}
 if(data.sugar&&(!onlyEmpty||!el('sugar-status').value)){el('sugar-status').value=data.sugar.status;el('sugar-value').value=data.sugar.value_g??'';el('sugar-basis').value=data.sugar.basis||'';el('sugar-quote').value=data.sugar.quote||'';}
 targets.forEach((_,i)=>el('allergy-'+i).dispatchEvent(new Event('change')));sugarVisibility();
}
function setMode(){
 el('assist-cards').hidden=!assisted;el('assist-progress').hidden=!assisted;el('review-confirm-wrap').hidden=assisted;el('review-confirm').required=!assisted;
 el('outputs-seen').disabled=assisted||Boolean(selected?.assistance_exposed);
 el('outputs-seen').hidden=assisted;document.querySelector('label[for=outputs-seen]').hidden=assisted;
 if(assisted||selected?.assistance_exposed)el('outputs-seen').value='true';
 el('reference-save').textContent=assisted?'확인·저장하고 다음 상품':'정답 검수 저장';
 if(assisted)renderCards();
}
function renderCards(focusId){
 el('assist-cards').replaceChildren();
 for(const key of [...targets,'sugar']){
  const card=document.createElement('div');card.className='assist-card'+(checks.has(key)?' confirmed':'');const title=document.createElement('h3');title.textContent=key==='sugar'?'당류':key;
  const state=document.createElement('p'),quote=document.createElement('p'),index=targets.indexOf(key);
  if(key==='sugar'){const s=el('sugar-status').value;state.textContent=s==='VERIFIED'?el('sugar-value').value+'g · '+el('sugar-basis').value:s==='UNSCORABLE'?'읽기 어려워 채점 제외':'사진에서 당류 수치와 기준량을 확인하지 못함';quote.textContent=el('sugar-quote').value;}
  else{state.textContent=statusText[el('allergy-'+index).value]||'확인 상태를 선택해 주세요.';quote.textContent=el('quote-'+index).value;}
  quote.className='candidate-quote';const actions=document.createElement('div');actions.className='card-actions';
  const confirm=document.createElement('button');confirm.type='button';confirm.id='check-'+(key==='sugar'?'sugar':index);confirm.textContent=checks.has(key)?'확인했어요 ✓':'사진과 맞아요';confirm.setAttribute('aria-pressed',String(checks.has(key)));
  confirm.onclick=()=>{
   const ids=key==='sugar'?['sugar-status',...(el('sugar-status').value==='VERIFIED'?['sugar-value','sugar-basis','sugar-quote']:[])]:['allergy-'+index,...(['CONTAINS','MAY_CONTAIN'].includes(el('allergy-'+index).value)?['quote-'+index]:[])];
   const bad=ids.find(id=>!el(id).checkValidity());if(bad){el('review-details').open=true;showStatus('review-status','이 항목의 상태와 근거 문구를 먼저 확인해 주세요.',true);el(bad).focus();return;}
   checks.add(key);renderCards(confirm.id);
  };
  const edit=document.createElement('button');edit.type='button';edit.className='secondary';edit.textContent='수정하기';edit.onclick=()=>{checks.delete(key);el('review-details').open=true;renderCards();el(key==='sugar'?'sugar-status':'allergy-'+index).focus();};
  const exclude=document.createElement('button');exclude.type='button';exclude.className='secondary';exclude.textContent='글자가 안 보여요 · 채점 제외';exclude.onclick=()=>{
   if(key==='sugar'){el('sugar-status').value='UNSCORABLE';el('sugar-value').value='';el('sugar-basis').value='';el('sugar-quote').value='';sugarVisibility();}
   else{el('allergy-'+index).value='UNSCORABLE';el('quote-'+index).value='';el('allergy-'+index).dispatchEvent(new Event('change'));}
   checks.add(key);renderCards();queueDraft();
  };
  actions.append(confirm,edit,exclude);card.append(title,state,quote,actions);el('assist-cards').append(card);
 }
 el('assist-progress').textContent='사진과 비교해 확인한 항목 '+checks.size+'/4 · 네 항목을 확인한 뒤 아래 저장 버튼을 누르세요.';
 if(focusId)document.getElementById(focusId)?.focus({preventScroll:true});
}
function queueDraft(){if(restoring||!selected)return;el('draft-status').textContent='입력 중 · 아직 정답으로 저장되지 않았어요.';clearTimeout(draftTimer);draftTimer=setTimeout(storeDraft,700);}
function storeDraft(){
 clearTimeout(draftTimer);if(!selected)return draftPending;
 const item=selected,payload={image_sha256:item.image_sha256,reference_revision:item.review?.revision||null,client_id:clientId,sequence:++sequence,fields:rawFields()};
 item.draft=payload;
 draftPending=draftPending.catch(()=>{}).then(()=>request('/api/verification/draft/'+item.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})).then(result=>{
  if(selected===item&&result.saved){item.draft=payload;el('draft-status').textContent='입력 내용 임시 보관됨 · 정답 저장은 아래 버튼으로 완료하세요.';}
 }).catch(error=>{if(selected===item)el('draft-status').textContent='임시 보관을 못 했어요. 창을 유지한 채 정답 저장을 눌러 주세요. '+error.message;});
 return draftPending;
}
function render(){
 restoring=true;selected=manifest.samples.find(x=>x.id===el('review-sample').value);if(!selected){restoring=false;return;}
 assisted=false;assistanceId=null;checks=new Set();el('reference-form').reset();el('review-confirm').checked=false;el('review-status').textContent='';el('assist-notice').textContent='처음이라면 쉬운 검수 시작을 누르세요. 임시 답안은 직접 확인 전까지 정답이 아닙니다.';el('outputs-seen').disabled=false;
 el('image-link').href=el('review-image').src='/api/verification/image/'+selected.id;el('review-image').alt=selected.name+' · 검수용 공개 사진';
 el('review-source').replaceChildren();const source=document.createElement('a');source.href=selected.source_url;source.target='_blank';source.rel='noopener';source.textContent='공개 자료 출처 ↗';el('review-source').append(source);
 el('reviewer-name').value=remember.name;el('developer-involved').value=remember.developer;
 const data=selected.draft?.fields||selected.review;
 if(data){fillFields(data);assistanceId=data.assistance_id||null;assisted=data.review_mode==='assisted'&&Boolean(assistanceId);el('draft-status').textContent=selected.draft?'이전 임시 입력을 복원했어요. 사진 확인은 다시 해 주세요.':'이 상품은 정답 저장됨 · 수정하면 사진을 다시 확인해 주세요.';}
 else el('draft-status').textContent='아직 정답으로 저장하지 않았어요.';
 el('review-details').open=!assisted;setMode();el('assist-start').disabled=!selected.image_available;el('reference-save').disabled=!selected.image_available;
 progress();el('review-sample').selectedOptions[0].textContent=selected.id+' · '+selected.name+(selected.review?' · 저장 완료':' · 미저장');restoring=false;
}
el('review-sample').onchange=async()=>{busyEditor(true);await storeDraft();render();busyEditor(false);};
el('assist-start').onclick=async()=>{
 const button=el('assist-start');button.disabled=true;
 try{const result=await request('/api/verification/assistance/'+selected.id,{method:'POST'});restoring=true;fillFields(result.fields,true);restoring=false;assisted=true;assistanceId=result.assistance_id;selected.assistance_exposed=true;checks=new Set();el('review-confirm').checked=false;el('assist-notice').textContent=result.notice;el('review-details').open=false;setMode();await storeDraft();if(!el('reviewer-name').value)el('reviewer-name').focus();else if(!el('developer-involved').value)el('developer-involved').focus();else el('assist-cards').scrollIntoView({block:'start',behavior:'smooth'});}
 catch(error){showStatus('review-status',error.message,true);}finally{restoring=false;button.disabled=false;}
};
el('reference-form').addEventListener('input',changed);
el('reference-form').addEventListener('change',changed);
function changed(event){
 if(restoring)return;const id=event.target.id;if(id==='review-confirm')return;
 // Text edits already arrive through input. Rebuilding a card again on blur
 // would remove the confirmation button between pointer-down and click.
 if(event.type==='change'&&event.target.matches('textarea,input:not([type=checkbox])'))return;
 if(id==='reviewer-name')remember.name=el(id).value;if(id==='developer-involved')remember.developer=el(id).value;
 if(id.startsWith('allergy-')||id.startsWith('quote-'))checks.delete(targets[Number(id.split('-')[1])]);if(id.startsWith('sugar-'))checks.delete('sugar');
 if(assisted)renderCards();queueDraft();
}
el('reference-form').onsubmit=async event=>{
 event.preventDefault();if(saving)return;const form=event.target;
 if(!form.checkValidity()){const bad=form.querySelector(':invalid');if(el('review-details').contains(bad))el('review-details').open=true;const label=bad.labels?.[0]?.textContent||'필수 입력';showStatus('review-status','아직 확인할 칸: '+label,true);bad.focus();return;}
 if(assisted&&checks.size!==4){showStatus('review-status','우유·땅콩·밀·당류에서 사진과 맞아요 또는 채점 제외를 눌러 주세요. 현재 '+checks.size+'/4 확인했어요.',true);return;}
 const item=selected,button=el('reference-save');saving=true;busyEditor(true);await storeDraft();
 const fields=rawFields(),verified=fields.sugar.status==='VERIFIED';
 const payload={revision:item.review?.revision||null,image_sha256:item.image_sha256,reviewer_name:fields.reviewer_name.trim(),prior_outputs_seen:assisted||selected.assistance_exposed||fields.prior_outputs_seen==='true',involved_in_development:fields.involved_in_development==='true',confirmed_directly:assisted?checks.size===4:el('review-confirm').checked,product_name:fields.product_name.trim()||null,net_quantity:fields.net_quantity.trim()||null,allergens:fields.allergens.map(x=>({...x,quote:x.quote.trim()})),sugar:{status:fields.sugar.status,value_g:verified?Number(fields.sugar.value_g):null,basis:verified?fields.sugar.basis.trim():null,quote:verified?fields.sugar.quote.trim():''},notes:fields.notes.trim(),review_mode:assisted?'assisted':'manual',assistance_id:assistanceId,assisted_checks:assisted?[...checks]:[]};
 try{
  item.review=await request('/api/verification/reference/'+item.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});item.draft=null;clearTimeout(draftTimer);progress();
  if(assisted){const next=manifest.samples.find(x=>!x.review);if(next){el('review-sample').value=next.id;render();showStatus('review-status',item.name+' 저장 완료. 다음 상품에서 쉬운 검수 시작을 누르세요.');el('assist-start').scrollIntoView({block:'center',behavior:'smooth'});}else{render();showStatus('review-status','10종 정답 저장 완료. 기존 결과를 다시 채점합니다.');await evaluate();}}
  else{render();showStatus('review-status','검수 내용을 저장했습니다. 수정 이력도 보존합니다.');}
 }catch(error){showStatus('review-status',error.message,true);}finally{saving=false;busyEditor(false);}
};
async function evaluate(){
 const button=el('rescore-button');button.disabled=true;el('evaluation-result').textContent='저장된 정답으로 기존 결과를 다시 채점하고 있어요. 새 API는 호출하지 않습니다.';
 try{
  const result=await request('/api/verification/rescore',{method:'POST'});const area=el('evaluation-result');area.replaceChildren();
  if(!result.completed){area.textContent=result.message;return;}
  const title=document.createElement('p');title.textContent=result.saved_products+'종 재평가 완료 · 새 API 호출 '+result.new_api_calls+'회 · 쉬운 검수 사용 '+result.assisted_reviews+'종';area.append(title);
  const table=document.createElement('table'),caption=document.createElement('caption');caption.textContent='저장한 사람 검수 기준의 결과';table.append(caption);
  const head=document.createElement('tr');for(const text of ['방법','알레르기 판정 일치','양성 정보 전달 · 자동검사','당류 값·기준량 일치']){const th=document.createElement('th');th.scope='col';th.textContent=text;head.append(th);}const thead=document.createElement('thead');thead.append(head);table.append(thead);
  const labels={VLM_ONLY:'VLM 단독',EVIDENCE_NO_DB:'근거 검증',EYES_DB:'DB 포함 EYES'},body=document.createElement('tbody');
  for(const [method,score] of Object.entries(result.primary.methods)){const row=document.createElement('tr');const pairs=score?[[score.decision_correct,score.decision_total],[score.known_positive_recalled,score.known_positive_total],[score.sugar_value_basis_correct,score.sugar_cases]]:[[0,0],[0,0],[0,0]];const th=document.createElement('th');th.scope='row';th.textContent=labels[method]||method;row.append(th);for(const [n,d] of pairs){const td=document.createElement('td');td.textContent=d?n+'/'+d:'채점 항목 없음';row.append(td);}body.append(row);}table.append(body);const wrap=document.createElement('div');wrap.className='table-wrap';wrap.append(table);area.append(wrap);
  const note=document.createElement('p');note.textContent='기존 공개 사진의 참고 답안을 보고 확인한 평가입니다. 독립 테스트나 실물 촬영 성능으로 해석하지 않습니다. 읽기 어려워 제외한 항목은 분모에서 빠집니다.';area.append(note);area.focus();
 }catch(error){showStatus('evaluation-result',error.message,true);}finally{progress();}
}
el('rescore-button').onclick=evaluate;
el('physical-form').onsubmit=async event=>{
 event.preventDefault();const button=event.target.querySelector('button');button.disabled=true;
 try{await request('/api/verification/physical',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reviewer_name:el('physical-reviewer').value.trim(),device:el('physical-device').value.trim(),physical_product:el('physical-product').value.trim(),checks:Object.fromEntries(Object.keys(physicalLabels).map(key=>[key,el('physical-'+key).value])),notes:el('physical-notes').value.trim(),performed_directly:el('physical-confirm').checked})});manifest.physical_records++;progress();showStatus('physical-status','직접 수행한 실물 확인 기록을 저장했습니다.');el('physical-confirm').checked=false;}catch(error){showStatus('physical-status',error.message,true);}finally{button.disabled=false;}
};
(async()=>{try{manifest=await request('/api/verification');for(const row of manifest.samples){const option=document.createElement('option');option.value=row.id;option.textContent=row.id+' · '+row.name+(row.review?' · 저장 완료':' · 미저장');el('review-sample').append(option);}render();await showAIReview();}catch(error){showStatus('review-progress',error.message,true);}})();

