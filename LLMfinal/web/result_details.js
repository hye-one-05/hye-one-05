/* Present verified decisions separately from product description. No inference. */
(function(root){
 'use strict';
 const vlmRoles={label_extraction:'상품 표시정보 해석',label_region_selection:'작은 표시의 확대 위치 확인',front_candidate_support:'앞면 사진으로 상품 후보 보완'};
 function processingSummary(info){
  if(!info||!['live','cached','stored_replay','not_used','unavailable'].includes(info.status))return null;
  const roles=[...new Set((Array.isArray(info.roles)?info.roles:[]).filter(x=>vlmRoles[x]))];
  const models=[...new Set([info.model,...(Array.isArray(info.models)?info.models:[])].filter(x=>typeof x==='string'&&x.trim()).map(x=>x.trim()))];
  const successful=['live','cached'].includes(info.status)&&roles.length>0&&models.length>0;
  if(['live','cached'].includes(info.status)&&!successful)return null;
  let title='확인 결과',detailTitle='이번 결과의 분석 방식',note='이번 결과는 VLM 호출 없이 상품정보를 조회했어요.';
  if(successful){title=info.status==='cached'?'VLM 저장 분석':'VLM 분석 결과';detailTitle='VLM이 맡은 역할';note=info.status==='cached'?'저장된 VLM 관측을 현재 확인 항목으로 다시 처리했어요.':'이번 사진에 이미지·문자 모델인 VLM을 실행했어요.';}
  else if(info.status==='stored_replay'){title='저장 분석 재생';note='저장된 분석 자료를 현재 확인 항목으로 다시 처리했어요. 지금 새 사진을 AI로 분석한 결과는 아니에요.';}
  else if(info.status==='unavailable')note='VLM 단계가 완료되지 않았어요. 확인 가능한 정보만 안내해요.';
  const lines=[note];
  if(models.length&&(successful||info.status==='stored_replay'))lines.push('모델: '+models.join(' / '));
  if(roles.length&&(successful||info.status==='stored_replay'))lines.push('맡은 일: '+roles.map(x=>vlmRoles[x]).join(' → '));
  if(successful&&roles.some(x=>x!=='front_candidate_support'))lines.push(info.ocr_verified?'사진에서 읽힌 OCR 문구를 근거로 대조했어요. 미확인 항목은 주의사항에서 확인해 주세요.':'대조할 문구가 부족해요. 확인이 필요한 표시는 추가 촬영해 주세요.');
  else if(successful)lines.push('후보의 이름·맛·용량을 확인해 선택해 주세요. 성분 안내는 선택한 상품의 DB 출처를 따라요.');
  const unavailable=(Array.isArray(info.unavailable_roles)?info.unavailable_roles:[]).filter(x=>vlmRoles[x]);
  if(successful&&unavailable.length)lines.push('완료하지 못한 단계: '+[...new Set(unavailable)].map(x=>vlmRoles[x]).join(' / '));
  return {title,detailTitle,lines,highlight:successful,candidateNote:successful&&roles.includes('front_candidate_support')?(info.status==='cached'?'저장된 VLM 관측으로 앞면 상품 후보를 보완했어요.':'VLM이 앞면의 그림과 문구로 상품 후보를 보완했어요.'):'',roles};
 }
 function sections(result){
  const warnings=[],outcomes=result.allergen_results||[],avoid=result.avoid_results||[];
  const description=result.replay_mode?'저장 분석 재생':result.source_mode==='catalog'?'상품 DB 기준':result.source_mode==='label'?'촬영한 표시정보 기준':result.front_candidates?.length?'상품 후보를 선택해 주세요.':result.capture_summary||'상품 확인이 더 필요해요.';
  for(const [kind,label] of [['CONTAINS','함유 표시 확인'],['MAY_CONTAIN','혼입 가능성 표시 확인']]){
   const direct=outcomes.filter(x=>x.decision===kind&&!x.source_conflict&&!['ingredient_table','composition_statement'].includes(x.source_kind));
   if(direct.length)warnings.push({kind,text:direct.map(x=>x.allergen).join(' · ')+': '+label});
  }
  for(const x of outcomes.filter(x=>x.decision==='CONTAINS'&&!x.source_conflict&&['ingredient_table','composition_statement'].includes(x.source_kind)))warnings.push({kind:'CONTAINS',text:x.allergen+' 관련 원료 '+x.ingredient_text+(x.source_kind==='composition_statement'&&Number.isFinite(x.percent)?' '+x.percent+'%':'')+' 포함 표시 확인'});
  const conflict=outcomes.filter(x=>x.source_conflict).map(x=>x.allergen);if(conflict.length)warnings.push({kind:'UNKNOWN',text:conflict.join(' · ')+': DB와 이번 사진의 표시가 달라 판단 보류'});
  const unknown=outcomes.filter(x=>x.decision==='UNKNOWN'&&!x.source_conflict).map(x=>x.allergen);if(unknown.length)warnings.push({kind:'UNKNOWN',text:unknown.join(' · ')+': 정보 부족, 전체 표시 확인 필요'});
  const absent=outcomes.filter(x=>x.decision==='NOT_DECLARED_IN_READ_LABEL'&&!x.source_conflict).map(x=>x.allergen);if(absent.length)warnings.push({kind:'UNKNOWN',text:absent.join(' · ')+': 읽은 표시에서 찾지 못함. 성분이 없다는 뜻은 아닙니다.'});
  const found=avoid.filter(x=>x.decision==='FOUND').map(x=>x.ingredient);if(found.length)warnings.push({kind:'FOUND',text:'기피 성분 '+found.join(' · ')+' 표시 확인'});
  const missing=avoid.filter(x=>x.decision!=='FOUND').map(x=>x.ingredient);if(missing.length)warnings.push({kind:'UNKNOWN',text:'기피 성분 '+missing.join(' · ')+': 포함 여부 미확인'});
  if(result.needs_additional_image)warnings.push({kind:'RETAKE',text:result.source_mode==='catalog'?'현재 포장과 DB가 다를 수 있어 원재료·알레르기 표시 재촬영이 필요합니다.':(result.requested_region||'원재료·알레르기 표시')+'를 추가 촬영해 주세요.'});
  const comparison=result.sugar_comparison;
  if(comparison?.decision==='WITHIN_LIMIT'||comparison?.decision==='EXCEEDS_LIMIT')warnings.push({kind:comparison.decision==='EXCEEDS_LIMIT'?'PREFERENCE':'NOTICE',text:'당류 100g당 '+Number(comparison.value_g_per_100g.toPrecision(6))+'g · 설정 기준 '+comparison.limit_g_per_100g+'g '+(comparison.decision==='EXCEEDS_LIMIT'?'초과':'이하')});
  else if(comparison?.decision==='UNKNOWN')warnings.push({kind:'UNKNOWN',text:comparison.reason==='volume_basis'?'당류: 부피 표시라 100g 중량 기준과 비교 보류':'당류: 100g 기준 비교에 필요한 수치·중량 미확인'});
  if(!warnings.length)warnings.push({kind:'NOTICE',text:'확인된 표시만 안내합니다. 이 결과로 섭취 안전을 확정하지 않습니다.'});
  const sugar=result.sugar&&Number.isFinite(result.sugar.value_g)?' · 당류 '+result.sugar.basis+' '+result.sugar.value_g+'g':'';
  return {description:description+sugar,warnings};
 }

 function unique(values){return [...new Set(values.map(value=>String(value??'').trim()).filter(Boolean))];}
 function compactSummary(result){
  const types=[
   ['CONTAINS','함유 표시'],['MAY_CONTAIN','혼입 가능성'],['CONFLICT','표시 불일치'],
   ['UNKNOWN','정보 부족'],['NOT_DECLARED_IN_READ_LABEL','읽은 표시 미확인'],
   ['FOUND','기피 성분 확인'],['AVOID_UNKNOWN','기피 성분 확인 필요'],
   ['SUGAR_LIMIT','당류 기준 비교']
  ];
  const buckets=new Map(types.map(([key,label])=>[key,{kind:key,label,items:[],names:[],note:key==='CONFLICT'?'판단 보류':key==='NOT_DECLARED_IN_READ_LABEL'?'성분이 없다는 뜻은 아니에요.':''}]));
  for(const item of result.allergen_results||[]){
   const material=String(item.allergen??'').trim();if(!material)continue;
   const kind=item.source_conflict?'CONFLICT':item.decision;
   if(!buckets.has(kind))continue;
   const group=buckets.get(kind);let text=material;
   if(kind==='CONTAINS'&&item.source_kind==='ingredient_table')text+=' · 관련 원료 포함';
   else if(kind==='CONTAINS'&&item.source_kind==='composition_statement')text+=' · 관련 원료 구성비'+(Number.isFinite(item.percent)?' '+item.percent+'%':' 표시');
   else if(['CONTAINS','MAY_CONTAIN'].includes(kind)&&item.source_kind==='variant_common')text+=' · 사진의 모든 맛 공통';
   group.items.push(text);group.names.push(material);
  }
  for(const item of result.avoid_results||[]){
   const material=String(item.ingredient??'').trim();if(!material)continue;
   const group=buckets.get(item.decision==='FOUND'?'FOUND':'AVOID_UNKNOWN');group.items.push(material);group.names.push(material);
  }
  const sugarComparison=result.sugar_comparison;
  if(sugarComparison&&['WITHIN_LIMIT','EXCEEDS_LIMIT'].includes(sugarComparison.decision)&&Number.isFinite(sugarComparison.value_g_per_100g)){
   const group=buckets.get('SUGAR_LIMIT');group.names.push('당류');group.items.push('100g당 '+Number(sugarComparison.value_g_per_100g.toPrecision(6))+'g · 기준 '+sugarComparison.limit_g_per_100g+'g '+(sugarComparison.decision==='EXCEEDS_LIMIT'?'초과':'이하'));
  }else if(sugarComparison?.decision==='UNKNOWN'){
   const group=buckets.get('SUGAR_LIMIT');group.names.push('당류');group.items.push(sugarComparison.reason==='volume_basis'?'부피·중량 단위가 달라 비교 보류':'수치·중량 확인 필요');
  }
  const groups=[...buckets.values()].filter(group=>group.items.length).map(group=>({...group,items:unique(group.items),names:unique(group.names),count:unique(group.names).length}));
  let nextStep='';
  if(result.needs_additional_image){
   const region=String(result.requested_region||'상품 표시사항');
   nextStep='다음 확인: '+(/영양|당류/.test(region)&&!/원재료|알레르기/.test(region)?'영양성분표의 당류·기준량':/원재료|알레르기/.test(region)?'원재료·알레르기 표시':/제품명|상품명|맛|용량/.test(region)?'앞면의 제품명·맛·용량':region);
  }
  return {groups,nextStep,processingNotice:String(result.processing_notice||'').trim(),totalConditions:groups.reduce((sum,group)=>sum+group.count,0)};
 }
 function detailsText(result){
  const details=sections(result);
  const scope=result.source_scope_note||result.source_scope||'확인된 표시정보를 안내하며 섭취 안전성을 확정하지 않아요.';
  return '주의사항 전체입니다. '+details.warnings.map((item,i)=>(i+1)+'번. '+item.text).join(' ')+' '+scope;
 }
 if(typeof module!=='undefined'&&module.exports)module.exports={sections,compactSummary,detailsText,processingSummary};
 if(typeof document==='undefined')return;
 let current=null,dialog=null,restoreFocusOnClose=true;
 const el=id=>document.getElementById(id);
 function closeDetails(restore=true){if(dialog?.open){restoreFocusOnClose=restore;dialog.close();}}
 function install(){
  if(el('warnings-summary'))return;
  const panel=el('warnings-panel'),title=el('warnings-title');if(!panel||!title)return;
  panel.classList.add('result-summary-panel');
  const heading=document.createElement('div');heading.className='warnings-summary-heading';panel.insertBefore(heading,title);heading.append(title);
  const open=document.createElement('button');open.id='warnings-details-open';open.type='button';open.className='text-button warning-details-button';open.setAttribute('aria-haspopup','dialog');open.setAttribute('aria-controls','warnings-details-dialog');heading.append(open);
  const list=document.createElement('ul');list.id='warnings-summary';list.className='warnings-summary';list.setAttribute('aria-label','개인별 중요 표시');panel.append(list);
  const next=document.createElement('p');next.id='warnings-next-step';next.className='warnings-next-step';panel.append(next);
  const processing=document.createElement('p');processing.id='warnings-processing-notice';processing.className='warnings-processing-notice';panel.append(processing);
  dialog=document.createElement('dialog');dialog.id='warnings-details-dialog';dialog.setAttribute('aria-labelledby','warnings-details-title');dialog.setAttribute('aria-describedby','warnings-details-scope');
  const modalHeading=document.createElement('div');modalHeading.className='modal-heading';const h=document.createElement('h2');h.id='warnings-details-title';h.tabIndex=-1;h.textContent='주의사항 전체';
  const close=document.createElement('button');close.id='warnings-details-close';close.type='button';close.className='text-button';close.textContent='닫기';close.setAttribute('aria-label','주의사항 전체 닫기');close.onclick=()=>closeDetails();modalHeading.append(h,close);dialog.append(modalHeading);
  const full=document.createElement('ol');full.id='warnings-details-list';full.className='warnings-details-list';full.setAttribute('aria-label','개인별 주의사항 상세');dialog.append(full);
  const scope=document.createElement('p');scope.id='warnings-details-scope';scope.className='muted small';dialog.append(scope);
  const evidence=document.createElement('button');evidence.id='warnings-evidence-open';evidence.type='button';evidence.className='button secondary';evidence.textContent='원재료·출처 자세히 보기';evidence.setAttribute('aria-haspopup','dialog');evidence.setAttribute('aria-controls','evidence-dialog');evidence.onclick=()=>{const target=el('evidence-dialog');closeDetails(!target);if(target&&!target.open)target.showModal();};dialog.append(evidence);
  document.body.append(dialog);
  open.onclick=()=>{if(current&&!dialog.open){restoreFocusOnClose=true;dialog.showModal();h.focus({preventScroll:true});}};
  dialog.addEventListener('close',()=>{if(dialog.open)return;const otherDialog=document.querySelector('dialog[open]');if(!otherDialog)root.EyesApp?.stopSpeaking();if(restoreFocusOnClose&&current&&el('result')&&!el('result').hidden&&!otherDialog)open.focus({preventScroll:true});});
 }
 function render(result){
  install();const replacedDialog=Boolean(dialog?.open);closeDetails(false);current=result;
  const processing=processingSummary(result.vlm_processing);
  el('result-title').textContent=processing?.title||'확인 결과';
  el('result-title').classList.toggle('vlm-active',Boolean(processing?.highlight));
  el('vlm-processing-detail').hidden=!processing;
  el('vlm-processing-title').textContent=processing?.detailTitle||'';
  el('vlm-processing-lines').replaceChildren(...(processing?.lines||[]).map(text=>{const p=document.createElement('p');p.textContent=text;return p;}));
  el('front-vlm-note').hidden=!processing?.candidateNote;el('front-vlm-note').textContent=processing?.candidateNote||'';
  const details=sections(result),summary=compactSummary(result),list=el('warnings-summary');
  el('speech-text').textContent=details.description;list.replaceChildren();
  el('speech-text').hidden=Boolean(processing?.highlight&&result.source_mode==='label'&&!result.sugar);
  for(const group of summary.groups){
   const row=document.createElement('li');row.className='warning-summary-group '+group.kind.toLowerCase();row.dataset.warningKind=group.kind;
   const label=document.createElement('strong');label.className='warning-summary-label';label.textContent=group.label+' '+group.count+'개';
   const value=document.createElement('span');value.className='warning-summary-value';value.textContent=group.items.join(' · ');
   row.append(label,value);
   if(group.note){const note=document.createElement('small');note.className='warning-summary-note';note.textContent=group.note;row.append(note);}
   list.append(row);
  }
  if(!summary.groups.length){const row=document.createElement('li');row.className='warning-summary-notice';row.textContent='개인별 표시 결과는 전체 주의사항에서 확인해 주세요.';list.append(row);}
  el('warnings-next-step').hidden=!summary.nextStep;el('warnings-next-step').textContent=summary.nextStep;
  el('warnings-processing-notice').hidden=!summary.processingNotice;el('warnings-processing-notice').textContent=summary.processingNotice;
  el('warnings-details-open').textContent='전체 '+details.warnings.length+'항목';
  el('warnings-details-open').setAttribute('aria-label','주의사항 전체 '+details.warnings.length+'항목 보기');
  el('warnings-details-list').replaceChildren(...details.warnings.map(item=>{const row=document.createElement('li');row.className='warning-detail '+item.kind.toLowerCase();row.textContent=item.text;return row;}));
  el('warnings-details-scope').textContent=result.source_scope_note||result.source_scope||'확인된 표시정보를 안내하며 섭취 안전성을 확정하지 않아요.';
  el('result').scrollTop=0;
  if(replacedDialog&&!el('result').hidden)el('result').focus({preventScroll:true});
 }
 root.EyesResultDetails={render,detailsSpeech(){return current?detailsText(current):'';},summary(){return current?compactSummary(current):null;}};
 root.addEventListener('eyes-ready',install);
 root.addEventListener('eyes-account-changing',()=>{closeDetails(false);current=null;});
 root.addEventListener('eyes-reset',()=>{const wasOpen=Boolean(dialog?.open);closeDetails(false);current=null;if(wasOpen)el('workspace')?.focus({preventScroll:true});});
})(typeof window==='undefined'?globalThis:window);
