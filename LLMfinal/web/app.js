'use strict';
const $ = id => document.getElementById(id);
let latest = null, selectedFile = null, currentSample = null, working = false, timer = null, previewUrl = null, resultPhotoUrl = null;
let currentSampleView = null;
let analysisEpoch = 0, profileSequence = 0, guideVoiceRequested = false;
let pendingProfileResult=null,profileRefreshPending=false;
let photoRequest=null;
let profileInputError=false;
let pendingCandidateResult=null,pendingResultSpeech=null,voiceState="idle";
let speechSequence=0,currentSpeech=null;
let guestToken=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
function endGuest(rotate=false){if(window.EyesAccount?.user)return;fetch('/api/guest/end',{method:'POST',headers:{'X-Eyes-Guest':guestToken},keepalive:true}).catch(()=>{});if(rotate)guestToken=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');}
const analysisRequests=window.EyesAnalysisRequests.create({api,onProgress:state=>{
  if(!working)return;
  if($('analysis-stage').textContent!==state.message)$('analysis-stage').textContent=state.message;
  window.dispatchEvent(new CustomEvent('eyes-analysis-stage',{detail:state}));
}});
const decisionLabels = {CONTAINS:'함유 표시 확인', MAY_CONTAIN:'혼입 가능성 표시', UNKNOWN:'전체 표시 확인 필요', NOT_DECLARED_IN_READ_LABEL:'읽은 표시에서 찾지 못함'};
const stateLabels = {contains:'함유 표시 확인', precaution:'혼입 주의문구 확인', unknown:'추가 확인이 필요해요', observed:'표시정보를 확인했어요'};
const fieldLabels = {product_name:'상품명',net_quantity:'용량',ingredients:'원재료',allergen:'알레르기 표시',sugar:'당류'};

function profile() {
  return {allergens:[...document.querySelectorAll('#allergen-options input:checked')].map(x=>x.value),
    avoid_ingredients:$('avoid').value.split(',').map(x=>x.trim()).filter(Boolean),
    sugar_limit_g_per_100g:$('sugar-enabled').checked ? Number($('sugar-limit').value) : null,
    explanation_length:$('explanation-length').value};
}
function profileSummary(){
  const current=profile(),items=[...new Set([...current.allergens,...current.avoid_ingredients])];
  if(current.sugar_limit_g_per_100g!=null)items.push(`당류 ${current.sugar_limit_g_per_100g}g/100g`);
  return items.join(' · ')||'아직 등록하지 않았어요';
}
function validateProfile(report=true){
  const avoids=$('avoid').value.split(',').map(x=>x.trim()).filter(Boolean),sugar=$('sugar-limit').value.trim();
  let message='',target='avoid';
  if(avoids.length>5)message='기피 성분은 쉼표로 구분해 최대 5개까지 등록할 수 있습니다. 초과한 항목은 자동으로 제외하지 않았습니다.';
  else if($('sugar-enabled').checked&&(!sugar||!Number.isFinite(Number(sugar))||Number(sugar)<0||Number(sugar)>100)){message='당류 기준은 0부터 100그램 사이의 숫자로 입력해 주세요.';target='sugar-limit';}
  if(message){if(!report)return false;profileInputError=true;const wasOpen=$('profile-dialog')?.open;if(!wasOpen)window.EyesLayout?.showProfile(false);showError(message);const focus=()=>{window.EyesProfilePages?.select(1);$(target).focus();};if(wasOpen)focus();else setTimeout(focus,0);return false;}
  if(profileInputError){profileInputError=false;$('error').hidden=true;if($('profile-editor-error'))$('profile-editor-error').hidden=true;}
  return true;
}
const speechOutput=window.EyesSpeech.createController(window,voiceStatus,{onVoicesChanged:refreshSpeechReadiness});
function voiceStatus(state){
  voiceState=state.state;
  window.dispatchEvent(new CustomEvent('eyes-speech-state',{detail:{state:state.state,requestId:currentSpeech?.requestId,purpose:currentSpeech?.purpose}}));
  $('voice-note').textContent=({queued:'',waiting:'음성 준비 중',speaking:'음성 안내 중',ended:''})[state.state]??state.message;
  if($('guide-dialog').open)$('speech-check-status').textContent=state.message;
  const note=$('camera-voice-status');
  if(note&&$('camera-dialog').open){note.hidden=!['error','unsupported'].includes(state.state);note.textContent=note.hidden?'':state.message;}
}
function refreshSpeechReadiness(){
  if($('device-voice-status'))$('device-voice-status').textContent=speechOutput.inspect().message;
  if($('device-camera-status'))$('device-camera-status').textContent=navigator.mediaDevices?.getUserMedia?
    '카메라 미리보기를 사용할 수 있어요. 촬영 버튼을 누르면 권한을 확인합니다.':'이 주소나 브라우저에서는 카메라 미리보기를 사용할 수 없어요. 기기 촬영 또는 사진 선택을 이용해 주세요.';
}
function stopSpeaking(){const previous=currentSpeech;const stopped=speechOutput.stop();voiceState='stopped';currentSpeech=null;if(previous)window.dispatchEvent(new CustomEvent('eyes-speech-state',{detail:{state:'stopped',...previous}}));return stopped;}
function speak(replay=false){
  if (!latest) return;
  if(latest.front_candidates?.length){showFrontCandidates();return;}
  speakText((replay?'다시 읽어드릴게요. ':'')+(window.EyesAssisted?.resultSpeech(latest)||latest.speech)+(window.EyesAccess?.automatic()?' '+window.EyesAccess.resultControls():''));
}
function speakText(text,options={}){
  if(window.EyesProfileVoice?.listening||typeof text!=='string'||!text.trim())return false;
  currentSpeech={requestId:++speechSequence,purpose:options.purpose||'guide'};
  window.dispatchEvent(new CustomEvent('eyes-speech-requested',{detail:{text,...currentSpeech}}));
  return speechOutput.speak(text);
}
function showFrontCandidates(){
  const candidates=latest?.front_candidates||[];
  if(working||refiningPending()||!candidates.length||document.querySelector('dialog[open]'))return;
  $('front-candidates-open').focus({preventScroll:true});
  $('front-candidates-dialog').showModal();
  $('front-candidates-list').querySelector('button')?.focus({preventScroll:true});
  if($('auto-voice').checked){
    const names=candidates.map((x,i)=>(i+1)+'번, '+x.name+', '+x.quantity+(window.EyesAccess?.automatic()?', '+EyesAccess.position($('front-candidates-list').children[i])+' 버튼':'')).join('. ');
    speakText(window.EyesAccess?.candidateGuide?.()||('상품을 확정하지 못해 후보 '+candidates.length+'개를 찾았어요. '+names+'. 맛과 용량이 같은 상품을 선택해 주세요. 목록에 없으면 표시 촬영을 선택해 주세요.'));
  }
}
function refiningPending(){return photoRequest?.kind==='refine'&&analysisRequests.pending;}
function canRefineFront(result){return Boolean(result&&!result.replay_mode&&result.source_mode==='capture_request'&&result.front_candidates?.length&&(result.images||[]).length===1&&(result.front_scan_deferred||result.catalog_lookup?.front_scan_deferred));}
function promptCandidates(){
  if(!working&&pendingCandidateResult&&latest===pendingCandidateResult){pendingCandidateResult=null;showFrontCandidates();}
}
function promptResultSpeech(){
  if(!working&&pendingResultSpeech&&latest===pendingResultSpeech){pendingResultSpeech=null;if($('auto-voice').checked&&!document.querySelector('dialog[open]'))speak();}
}
function showError(message){$('error').textContent=message;$('error').hidden=false;$('error').focus();window.dispatchEvent(new CustomEvent('eyes-service-error',{detail:{message}}));}
function setBusy(value){
  working=value;$('busy').hidden=!value;if(value)$('error').hidden=true;
  $('workspace').setAttribute('aria-busy',String(value));
  document.querySelectorAll('button,input,select').forEach(el=>{ if(!['stop','analysis-progress-speak','analysis-progress-stop','phone-preview-toggle','view-repeat-guide','view-stop-voice'].includes(el.id)&&!el.closest('.phone-dialog-tools')&&!el.matches('[data-display-settings-open]')&&!el.closest('#display-settings-dialog')) el.disabled=value; });
  if(!value&&!$('sample-select').options.length)$('sample-button').disabled=true;
  if(!value)$('nav-result').disabled=!latest;
  $('retry-profile-result').disabled=value||profileRefreshPending;
  if(!value&&refiningPending()){
    for(const button of $('front-candidates-list').querySelectorAll('button'))button.disabled=true;
    $('front-refine').disabled=true;
    $('front-candidates-open').disabled=true;
  }
  if(value){ stopSpeaking();$('busy').tabIndex=-1;$('busy').focus({preventScroll:true});clearInterval(timer);let seconds=0;$('elapsed').textContent='0';$('analysis-stage').textContent='사진을 확인하고 있어요.';$('analysis-wait-note').textContent='';$('analysis-wait-note').hidden=true;timer=setInterval(()=>{$('elapsed').textContent=String(++seconds);if(seconds===30){$('analysis-wait-note').textContent='분석 중이에요. 같은 사진을 다시 보내지 않아도 돼요.';$('analysis-wait-note').hidden=false;}},1000); }
  else {clearInterval(timer);timer=null;}
  window.dispatchEvent(new CustomEvent('eyes-analysis-busy',{detail:{busy:value}}));
  if(!value){promptCandidates();promptResultSpeech();}
}
async function api(path, options={}, timeoutMs=180000){
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),timeoutMs);
  try{ const headers=new Headers(options.headers||{});if(!window.EyesAccount?.user)headers.set('X-Eyes-Guest',guestToken);const response=await fetch(path,{...options,headers,signal:controller.signal});let payload;
    try{payload=await response.json();}catch{throw new Error('서버 응답을 읽지 못했습니다. 연결을 확인해 주세요.');}
    if(!response.ok){const error=new Error(typeof payload.detail==='string'?payload.detail:'요청을 처리하지 못했습니다.');error.status=response.status;throw error;}
    return payload;
  }catch(error){if(error.name==='AbortError')throw new Error('분석 시간이 길어지고 있습니다. 잠시 후 다시 확인해 주세요.');if(error instanceof TypeError)throw new Error('서버에 연결하지 못했습니다. 실행 창과 네트워크 연결을 확인해 주세요.');throw error;}
  finally{clearTimeout(timeout);}
}
function validFile(file){
  if(file.size>12*1024*1024){showError('12MB 이하의 사진을 선택해 주세요.');return;}
  if(!['image/jpeg','image/png','image/webp'].includes(file.type)&&!(file.type===''&&/\.(jpe?g|png|webp)$/i.test(file.name))){showError('JPG, PNG 또는 WEBP 사진을 선택해 주세요.');return false;}
  return true;
}
function clearFile(){
  selectedFile=null;$('selected-file').hidden=true;
  for(const id of ['file-input','camera-input'])$(id).value='';
  if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;}$('file-preview').removeAttribute('src');
}
function setResultPhoto(file){
  if(resultPhotoUrl)URL.revokeObjectURL(resultPhotoUrl);
  resultPhotoUrl=file instanceof Blob?URL.createObjectURL(file):null;
  if(resultPhotoUrl)$('result-preview').src=resultPhotoUrl;else $('result-preview').removeAttribute('src');
  $('result-photo').hidden=!resultPhotoUrl;$('workspace').classList.toggle('has-result-photo',Boolean(resultPhotoUrl));
}
function selectFile(file){
  if(working||!file||!validFile(file))return;
  discardPhotoRequest();$('error').hidden=true;
  selectedFile=file;currentSample=null;currentSampleView=null;
  if(previewUrl)URL.revokeObjectURL(previewUrl);
  previewUrl=URL.createObjectURL(file);$('file-preview').src=previewUrl;$('file-name').textContent=file.name;
  $('selected-file').hidden=false;$('analyze-button').focus();
  window.dispatchEvent(new Event('eyes-file-selected'));
}
async function analyzeFile(file,additional=false){
  if(working||!file||!validFile(file))return;
  if(!validateProfile())return;
  const form=new FormData();form.append('image',file);form.append('profile',JSON.stringify(profile()));
  form.append('visual_front','true');
  form.append('front_mode','quick');
  if(additional&&latest){form.append('previous_id',latest.analysis_id);if((latest.images||[]).length>=2)form.append('replace_additional','true');}
  await submitPhoto({kind:'file',form,additional,path:'/api/analyze',profile:JSON.stringify(profile())});
}
async function analyzeSample(additional=false){
  if(working||!validateProfile())return;const id=additional?currentSample:$('sample-select').value;if(!id)return;
  const view=additional?'full':($('sample-select').selectedOptions[0]?.dataset.initialView||'partial');
  const body={sample_id:id,view,profile:profile()};
  if(additional&&latest)body.previous_id=latest.analysis_id;
  await submitPhoto({kind:'sample',body,additional,path:'/api/analyze-sample',sampleId:id,sampleView:view,profile:JSON.stringify(profile())});
}
function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');}
function discardPhotoRequest(){analysisRequests.stop();photoRequest=null;$('request-recovery').hidden=true;}
function requestError(error,request){
  if(error.stale||request.epoch!==analysisEpoch)return;
  showError(error.message);request.reuse=Boolean(error.reuseRequest);
  $('recover-analysis').hidden=!error.recoverable;
  $('retry-analysis').hidden=Boolean(error.recoverable)||[400,401,403,413,422,429].includes(error.status);
  $('retry-analysis').textContent=request.result?'안내 다시 불러오기':request.kind==='refine'?'정밀검색 다시 요청':'같은 사진 다시 확인';
  $('request-recovery').hidden=$('recover-analysis').hidden&&$('retry-analysis').hidden;
}
async function displayPhoto(result,request){
  if(request.epoch!==analysisEpoch)return;
  request.result=result;
  if(request.profile!==JSON.stringify(profile()))result=await api('/api/rephrase',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({analysis_id:result.analysis_id,profile:profile()})});
  if(request.epoch!==analysisEpoch)return;
  if(request.kind==='sample'){currentSample=request.sampleId;currentSampleView=request.sampleView;}
  if(request.kind==='refine'){currentSample=null;currentSampleView=null;}
  if(!request.additional)setResultPhoto(request.kind==='file'?request.form.get('image'):null);
  $('error').hidden=true;$('request-recovery').hidden=true;photoRequest=null;render(result);
}
async function submitPhoto(request){
  if(working)return;
  clearProfileRefresh();
  analysisEpoch++;profileSequence++;request.epoch=analysisEpoch;
  if(!request.reuse||!request.id)request.id=requestId();
  request.reuse=false;
  if(request.kind==='file')request.form.set('request_id',request.id);else request.body.request_id=request.id;
  const options=request.kind==='file'?{method:'POST',body:request.form}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request.body)};
  photoRequest=request;$('request-recovery').hidden=true;
  if(!request.additional){latest=null;$('result').hidden=true;setResultPhoto(null);if(request.kind==='file'){currentSample=null;currentSampleView=null;}}
  setBusy(true);
  try{await displayPhoto(await analysisRequests.submit(request.id,request.path,options),request);}
  catch(error){requestError(error,request);}
  finally{if(request.epoch===analysisEpoch)setBusy(false);}
}
async function recoverPhoto(){
  if(working||!photoRequest)return;
  const request=photoRequest;setBusy(true);$('request-recovery').hidden=true;
  try{await displayPhoto(await analysisRequests.recover(),request);}
  catch(error){requestError(error,request);}
  finally{if(request.epoch===analysisEpoch)setBusy(false);}
}
function render(result){
  clearProfileRefresh();
  stopSpeaking();$('voice-note').textContent='';
  latest=result;$('result').hidden=false;$('empty-state').hidden=true;
  $('nav-result').disabled=false;
  const ingredientSource=x=>['ingredient_table','composition_statement'].includes(x.source_kind);
  $('result-state').className='state '+result.priority;$('result-state').textContent=result.priority==='contains'&&(result.allergen_results||[]).some(x=>x.decision==='CONTAINS'&&ingredientSource(x))?'관련 원료 포함 확인':(stateLabels[result.priority]||'확인 결과');
  const lookupLabels={matched:'상품 DB에서 제품을 찾았어요',not_found:'상품 확인이 더 필요해요',identity_incomplete:'정확한 제품 확인 필요',ambiguous:'여러 제품 후보 · 재확인 필요',conflict:'제품 정보 불일치 · 연결 보류',stale:'현재 포장 표시 재확인 필요',unavailable:'DB 연결 대신 표시사항 확인'};
  $('catalog-result-info').hidden=!result.catalog_lookup&&!result.replay_mode;$('catalog-result-status').textContent=result.replay_mode?'저장 분석 재생 · '+(result.replay_source_mode==='catalog'?'직접 선택한 DB 예시':'저장 관측과 OCR 문구 대조'):result.front_candidates?.length?'앞면으로 찾은 상품 후보':result.source_mode==='catalog'?'정보 출처':result.source_mode==='label'?'사진에서 읽고 대조한 표시정보':lookupLabels[result.catalog_lookup?.status]||'촬영한 표시사항으로 안내합니다';
  $('catalog-source-list').replaceChildren();
  const sources=result.catalog_sources|| (result.previous_catalog?[result.previous_catalog.source]:[]);
  for(const source of sources){const p=document.createElement('p');const a=document.createElement('a');try{const url=new URL(source.url);if(url.protocol==='https:'){a.href=url.href;a.target='_blank';a.rel='noopener noreferrer';a.textContent=source.name||'정보 출처';p.append(a);}}catch{}const date=new Date(source.retrieved_at);p.append(document.createTextNode(' · 확인일 '+(Number.isNaN(date.getTime())?'미확인':date.toLocaleDateString('ko-KR',{timeZone:'Asia/Seoul'}))));$('catalog-source-list').append(p);}
  if(result.previous_catalog){const p=document.createElement('p');p.textContent='이전 DB: '+result.previous_catalog.product_name+' · '+result.previous_catalog.allergen_results.map(x=>x.allergen+' '+(decisionLabels[x.decision]||x.decision)).join(', ');$('catalog-source-list').append(p);}
  $('product-name').textContent=result.product_name?result.product_name+(result.net_quantity?' · '+result.net_quantity:''):'';
  const nameSentence=result.product_name?'상품은 '+result.product_name+(result.net_quantity?', '+result.net_quantity+'입니다.':'입니다.') : '';
  $('speech-text').textContent=nameSentence?result.speech.replace(nameSentence,'').trim():result.speech;
  const canAdd=(result.images||[]).length<2;
  const candidates=result.front_candidates||[];
  $('front-refine').hidden=!canRefineFront(result);
  if($('front-candidates-dialog').open)$('front-candidates-dialog').close();
  $('front-candidates-list').replaceChildren();$('front-candidates-open').hidden=!candidates.length;$('additional-button').hidden=Boolean(candidates.length);
  for(const [index,candidate] of candidates.entries()){const button=document.createElement('button');button.type='button';button.className='button secondary';button.setAttribute('aria-label',(index+1)+'번 후보, '+candidate.name+' · '+candidate.quantity+' '+String(candidate.manufacturer||'').split('_')[0]);if(index<9)button.setAttribute('aria-keyshortcuts',String(index+1));const title=document.createElement('strong');title.textContent=candidate.name+' · '+candidate.quantity;const source=document.createElement('span');source.textContent=String(candidate.manufacturer||'').split('_')[0];button.append(title,document.createTextNode(' '),source);button.onclick=()=>confirmProduct(candidate.id);$('front-candidates-list').append(button);}
  $('restart-latest').hidden=!(result.merge_blocked&&(result.images||[]).length===2);
  $('clarification').hidden=!result.needs_additional_image&&!candidates.length;
  $('clarification').querySelector('strong').textContent=canAdd?'한 부분만 더 확인할게요':'표시를 다시 촬영할 수 있어요';
  $('requested-region').textContent=`필요한 부분은 ${result.requested_region||'상품의 표시사항'}입니다. `+(canAdd?'이 부분이 보이는 사진을 추가해 주세요.':'다시 촬영하면 마지막 표시 사진을 교체해 확인합니다.');
  $('additional-camera').textContent=canAdd?'카메라로 추가 확인':'표시 다시 촬영';
  $('additional-button').textContent=canAdd?'같은 상품의 사진 추가':'표시 사진 교체';
  document.querySelector('.clarification-actions').hidden=false;
  $('sample-more').hidden=Boolean(result.replay_mode)||!currentSample||currentSampleView==='full';
  $('evidence-list').replaceChildren();$('evidence-canvas').hidden=true;
  const records=(result.evidence||[]).filter((item,index,all)=>item.status!=='CATALOG_SUPPORTED'||all.findIndex(x=>x.status==='CATALOG_SUPPORTED'&&x.field===item.field&&x.quote===item.quote&&x.source?.url===item.source?.url)===index);
  if(!records.length){const p=document.createElement('p');p.className='small muted';p.textContent='확정할 수 있는 근거 문구를 찾지 못했어요.';$('evidence-list').append(p);}
  records.forEach((item,index)=>{
    const node=document.createElement('div');node.className='evidence-item';
    const heading=document.createElement('strong');heading.textContent=fieldLabels[item.field]||'표시정보';
    const quote=document.createElement('p');quote.textContent=`“${item.quote}”`;
    const sourceLabels={ingredient_table_component:'원재료명과 OCR 성분을 대조함',positive_composition_ratio:'원료 구성비와 OCR 수치를 대조함'};
    const state=document.createElement('span');state.className='evidence-status'+(['OCR_SUPPORTED','CATALOG_SUPPORTED'].includes(item.status)?'':' unconfirmed');state.textContent=result.replay_mode?(item.status==='CATALOG_SUPPORTED'?'저장 DB 문구':item.status==='OCR_SUPPORTED'?'저장 OCR 문구와 대조됨 · 새 사진 분석 아님':'저장 관측의 근거가 충분하지 않음'):item.status==='CATALOG_SUPPORTED'?'상품 DB의 표시정보':item.status==='OCR_SUPPORTED'?(sourceLabels[item.support_method]||(item.support_method&&item.support_method!=='exact_quote'?'OCR 항목과 주의문맥을 대조함':'OCR 문구와 대조됨')):item.status==='CONFLICT'?'표시 문맥이 달라 재확인 필요':'OCR 근거가 충분하지 않음';
    node.append(heading,quote,state);
    if(!result.replay_mode&&item.lines?.length){const button=document.createElement('button');button.className='text-button';button.type='button';button.textContent='사진에서 위치 보기';button.onclick=()=>drawEvidence(item);node.append(document.createTextNode(' '),button);}
    $('evidence-list').append(node);
  });
  if(result.product_details?.ingredients&&!records.some(x=>x.field==='ingredients'&&x.quote===result.product_details.ingredients)){const item=document.createElement('div');item.className='evidence-item';const title=document.createElement('strong');title.textContent=result.replay_mode?'저장된 원재료 표시 문구':result.product_details.scope==='catalog'?'상품 DB의 원재료 표시':'사진에서 확인한 원재료 표시';const quote=document.createElement('p');quote.textContent=result.product_details.ingredients;item.append(title,quote);$('evidence-list').append(item);}
  if(result.label_check){
    const details=document.createElement('details'),summary=document.createElement('summary');summary.textContent=result.replay_mode?'저장 OCR 문구 · 새 사진 분석 아님':'이번 사진에서 읽힌 글자 · 자동 OCR';details.append(summary);
    const note=document.createElement('p');note.textContent=result.label_check.scope;details.append(note);
    for(const line of result.label_check.ocr_lines||[]){const p=document.createElement('p');p.className='small';p.textContent=line.text;details.append(p);}
    $('evidence-list').append(details);
  }
  $('result-meta').textContent=result.replay_mode?'저장 분석 재생 · 설명 카드 · 새 OCR/AI 호출 없음':`확인한 사진 ${(result.images||[]).length}장 · ${result.source_mode==='catalog'?'상품 DB 조회 · ':result.source_mode==='capture_request'?'추가 표시 촬영 필요 · ':result.cache_hit?'이전 분석 재사용 · ':''}${Number(result.latency_seconds||0).toFixed(1)}초`;
  document.querySelector('.scope-note').textContent=result.source_scope_note||'현재 사진의 표시정보를 안내합니다. 읽히지 않은 성분의 포함 여부나 섭취 안전성을 확정하지 않아요.';
  setNavigation('nav-result');$('result').focus({preventScroll:true});$('result').scrollIntoView({behavior:'smooth',block:'nearest'});
  window.EyesResultDetails?.render(result);
  pendingCandidateResult=candidates.length?result:null;
  pendingResultSpeech=!candidates.length&&$('auto-voice').checked?result:null;
  window.dispatchEvent(new CustomEvent('eyes-result',{detail:result}));
  promptCandidates();
  promptResultSpeech();
}
async function confirmProduct(productId){
  if(working||!latest||refiningPending())return;
  discardPhotoRequest();
  const body={analysis_id:latest.analysis_id,product_id:productId,profile:profile()},epoch=++analysisEpoch;profileSequence++;
  $('front-candidates-dialog').close();setBusy(true);
  try{const result=await api('/api/confirm-product',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(epoch===analysisEpoch)render(result);}
  catch(error){if(epoch===analysisEpoch)showError(error.message);}finally{if(epoch===analysisEpoch)setBusy(false);}
}
async function refineFront(){
  if(working||refiningPending()||!canRefineFront(latest)||!validateProfile())return;
  const body={analysis_id:latest.analysis_id,image_index:0,profile:profile(),front_mode:'full'};
  $('front-candidates-dialog').close();
  await submitPhoto({kind:'refine',body,additional:true,path:'/api/restart-from-image',profile:JSON.stringify(profile())});
}
async function drawEvidence(item){
  const index=latest.images.findIndex(image=>image.image_id===item.image_id);if(index<0)return;
  const image=new Image();image.onload=()=>{const canvas=$('evidence-canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;const ctx=canvas.getContext('2d');ctx.drawImage(image,0,0);ctx.strokeStyle='#d92626';ctx.lineWidth=3;ctx.fillStyle='#ffcf0030';for(const line of item.lines){ctx.beginPath();line.polygon.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath();ctx.fill();ctx.stroke();}canvas.hidden=false;};image.src=`/api/images/${latest.analysis_id}/${index}`;
}
async function changedProfile(){
  if(!validateProfile(false))return;
  $('sugar-fields').hidden=!$('sugar-enabled').checked;
  $('profile-summary').textContent=profileSummary();
  savePreferences();
  await refreshProfileResult();
}
function clearProfileRefresh(){
  pendingProfileResult=null;profileRefreshPending=false;
  $('profile-result-recovery').hidden=true;
  $('retry-profile-result').disabled=working;
}
function updateProfileRefresh(){
  $('profile-result-recovery').hidden=!pendingProfileResult;
  $('profile-result-status').textContent=profileRefreshPending?'변경한 확인 항목으로 안내를 갱신하고 있어요.':'변경한 확인 항목의 안내를 불러오지 못했어요. 다시 요청해 주세요.';
  $('retry-profile-result').disabled=working||profileRefreshPending;
}
async function refreshProfileResult(){
  const previous=latest||pendingProfileResult;
  if(!previous||working||!validateProfile())return;
  const sequence=++profileSequence,epoch=analysisEpoch,analysisId=previous.analysis_id,requestedProfile=profile();
  pendingProfileResult=previous;profileRefreshPending=true;
  latest=null;pendingCandidateResult=null;pendingResultSpeech=null;stopSpeaking();
  $('result').hidden=true;$('nav-result').disabled=true;$('empty-state').hidden=true;
  for(const id of ['front-candidates-dialog','warnings-details-dialog','full-speech-dialog','evidence-dialog'])if($(id)?.open)$(id).close();
  updateProfileRefresh();
  const current=()=>sequence===profileSequence&&epoch===analysisEpoch&&pendingProfileResult?.analysis_id===analysisId;
  try{
    const result=await api('/api/rephrase',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({analysis_id:analysisId,profile:requestedProfile})});
    if(current()&&JSON.stringify(requestedProfile)===JSON.stringify(profile())){$('error').hidden=true;render(result);}
  }catch(error){if(current())showError(error.message);}
  finally{if(current()){profileRefreshPending=false;updateProfileRefresh();}}
}
function savePreferences(){
  if(!validateProfile())return false;
  window.EyesAccount?.refreshIdentity();
  if(window.EyesAccount?.user){window.EyesAccount.scheduleSave();return true;}
  const message='이번 이용에만 적용해요. 창을 닫으면 저장하지 않아요.';
  if($('profile-save-status').textContent!==message)$('profile-save-status').textContent=message;
  return true;
}
async function restartLatest(){
  if(working||!latest)return;
  discardPhotoRequest();
  const body={analysis_id:latest.analysis_id,image_index:latest.images.length-1,profile:profile()};
  const epoch=++analysisEpoch;profileSequence++;setBusy(true);
  try{const result=await api('/api/restart-from-image',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(epoch===analysisEpoch){currentSample=null;currentSampleView=null;clearFile();setResultPhoto(null);render(result);}}catch(error){if(epoch===analysisEpoch)showError(error.message);}finally{if(epoch===analysisEpoch)setBusy(false);}
}
function reset(){pendingCandidateResult=null;pendingResultSpeech=null;clearProfileRefresh();endGuest(true);window.EyesCamera?.close();analysisRequests.stop();photoRequest=null;$('request-recovery').hidden=true;if($('front-candidates-dialog').open)$('front-candidates-dialog').close();analysisEpoch++;profileSequence++;setBusy(false);stopSpeaking();latest=null;currentSample=null;currentSampleView=null;clearFile();setResultPhoto(null);$('additional-input').value='';$('result').hidden=true;$('error').hidden=true;$('empty-state').hidden=true;$('nav-result').disabled=true;setNavigation('nav-capture');$('workspace').focus();window.dispatchEvent(new Event('eyes-reset'));}

function applyPreferences(saved={}){
  document.querySelectorAll('#allergen-options input').forEach(input=>input.checked=(saved.allergens||[]).slice(0,10).includes(input.value));
  $('avoid').value=(saved.avoid_ingredients||[]).join(', ');$('sugar-enabled').checked=saved.sugar_limit_g_per_100g!=null;$('sugar-limit').value=saved.sugar_limit_g_per_100g??10;
  $('explanation-length').value=saved.explanation_length==='short'?'short':'standard';$('auto-voice').checked=window.EyesAccess?EyesAccess.automatic():saved.auto_voice!==false;$('profile-auto-voice').checked=$('auto-voice').checked;
  $('sugar-fields').hidden=!$('sugar-enabled').checked;
  $('profile-summary').textContent=profileSummary();
}

function setNavigation(id){document.querySelectorAll('.sidebar-nav .nav-item:not(.guide-trigger)').forEach(button=>{button.classList.toggle('active',button.id===id);button.removeAttribute('aria-current');});$(id).setAttribute('aria-current','location');}
function openProfile(focus=true){document.querySelector('.profile').classList.add('expanded');$('profile-toggle').setAttribute('aria-expanded','true');$('profile-toggle').textContent='접기';setNavigation('nav-profile');if(focus){document.querySelector('.profile').scrollIntoView({block:'start'});$('avoid').focus({preventScroll:true});}}

async function initialize(){
  let choices=['우유','땅콩','밀','대두','달걀','새우','오징어','게','조개류','쇠고기','돼지고기','닭고기','메밀','고등어','복숭아','토마토','호두','잣'];
  try{const health=await api('/api/health');if(health.privacy_mode!=='guest_memory_only_v1'){showError('이 주소는 이전 실행 버전입니다. EYES 폴더의 start.cmd로 최신 서비스를 실행해 주세요. 개인정보 저장 정책이 다른 버전에서는 촬영을 시작하지 않습니다.');document.querySelectorAll('button,input,select').forEach(e=>e.disabled=true);return;}if(Array.isArray(health.allergens)&&health.allergens.length)choices=health.allergens;$('cost-mode-note').hidden=Boolean(health.external_ai_enabled&&!health.offline_demo);$('cost-mode-note').textContent=health.offline_demo?'저장된 분석만 재생해요. 새 사진 분석은 꺼져 있어요.':health.external_ai_enabled?'':'새 사진 분석을 사용할 수 없어요. 저장된 예시를 이용해 주세요.';$('analysis-mode-badge').hidden=$('cost-mode-note').hidden;$('analysis-mode-badge').lastChild.textContent=health.offline_demo?' 저장 분석 재생':' 저장 예시만 이용 가능';}catch{showError('서비스 연결을 확인하지 못했습니다. start.cmd로 실행한 주소인지 확인하고 새로고침해 주세요.');document.querySelectorAll('button,input,select').forEach(e=>e.disabled=true);return;}
  choices.forEach((value,index)=>{const label=document.createElement('label');const input=document.createElement('input');input.type='checkbox';input.value=value;input.id=`allergen-${index}`;input.checked=false;input.addEventListener('change',()=>{if(profile().allergens.length>10){input.checked=false;showError('알레르기 확인 항목은 10개까지 선택해 주세요.');return;}changedProfile();});label.append(input,document.createTextNode(value));$('allergen-options').append(label);});
  // Remove guest data left by older versions; this flow uses memory only.
  try{for(const key of ['eyes-profile','eyes-display-name','eyes-profile-reviewed-guest'])localStorage.removeItem(key);}catch{}
  $('sugar-fields').hidden=!$('sugar-enabled').checked;
  $('profile-summary').textContent=profileSummary();
  $('profile-toggle').onclick=()=>{const expanded=document.querySelector('.profile').classList.toggle('expanded');$('profile-toggle').setAttribute('aria-expanded',String(expanded));$('profile-toggle').textContent=expanded?'접기':'확인 항목 변경';};
  ['avoid','sugar-enabled','sugar-limit','explanation-length'].forEach(id=>$(id).addEventListener('change',changedProfile));
  ['avoid','sugar-limit'].forEach(id=>$(id).addEventListener('input',()=>{if(profileInputError)validateProfile(false);}));
  ['file-input','camera-input'].forEach(id=>$(id).addEventListener('change',event=>selectFile(event.target.files[0])));
  $('additional-input').addEventListener('change',event=>{const file=event.target.files[0];event.target.value='';analyzeFile(file,true);});
  $('analyze-button').onclick=()=>analyzeFile(selectedFile);$('clear-file').onclick=clearFile;
  $('recover-analysis').onclick=recoverPhoto;$('retry-analysis').onclick=async()=>{if(!photoRequest||working)return;const request=photoRequest;if(!request.result){submitPhoto(request);return;}setBusy(true);try{await displayPhoto(request.result,request);}catch(error){requestError(error,request);}finally{if(request.epoch===analysisEpoch)setBusy(false);}};
  $('retry-profile-result').onclick=refreshProfileResult;
  $('analysis-progress-speak').onclick=()=>speakText($('analysis-stage').textContent+' '+$('analysis-wait-note').textContent);
  $('analysis-progress-stop').onclick=stopSpeaking;
  $('restart-latest').onclick=restartLatest;
  $('nav-capture').onclick=()=>{setNavigation('nav-capture');$('workspace').focus();$('workspace').scrollIntoView({block:'start'});};
  $('nav-profile').onclick=()=>openProfile();
  $('nav-result').onclick=()=>{if(latest){setNavigation('nav-result');$('result').focus();$('result').scrollIntoView({block:'start'});}};
  $('top-new-analysis').onclick=reset;
  document.querySelectorAll('.guide-trigger').forEach(button=>button.addEventListener('click',()=>{refreshSpeechReadiness();$('guide-dialog').showModal();}));
  $('voice-test').onclick=()=>{guideVoiceRequested=true;speakText('안녕하세요. EYES 음성 안내입니다. 이 소리가 들리면 상품의 확인 결과를 음성으로 들을 수 있어요.');};
  $('voice-test-stop').onclick=()=>{const stopped=stopSpeaking();$('speech-check-status').textContent=stopped?'시험 음성을 중지했어요.':'음성을 중지하지 못했어요. 브라우저의 소리를 꺼 주세요.';};
  $('guide-dialog').addEventListener('close',()=>{if(guideVoiceRequested)stopSpeaking();guideVoiceRequested=false;$('speech-check-status').textContent='분석 없이 음성을 시험할 수 있어요. 카메라나 마이크는 켜지지 않습니다.';});
  $('sample-button').onclick=()=>analyzeSample();$('sample-more').onclick=()=>analyzeSample(true);
  $('front-candidates-open').onclick=showFrontCandidates;
  $('front-refine').onclick=refineFront;
  $('front-candidates-close').onclick=()=>{stopSpeaking();$('front-candidates-dialog').close();};
  $('front-candidates-dialog').addEventListener('cancel',stopSpeaking);
  $('front-candidates-none').onclick=()=>{$('front-candidates-dialog').close();window.EyesCamera?.open({additional:true});};
  $('speak').onclick=()=>speak(true);$('stop').onclick=()=>{$('voice-note').textContent=stopSpeaking()?'음성 안내를 중지했어요.':'음성을 중지하지 못했어요. 브라우저의 소리를 꺼 주세요.';};
  document.querySelectorAll('[data-file-input]').forEach(button=>button.addEventListener('click',()=>{if(working)return;if(button.dataset.fileInput==='camera-input'&&window.EyesCamera)window.EyesCamera.open();else $(button.dataset.fileInput).click();}));
  ['file-input','camera-input','additional-input'].forEach(id=>{$(id).tabIndex=-1;$(id).setAttribute('aria-hidden','true');});
  refreshSpeechReadiness();
  try{const samples=await api('/api/samples');samples.forEach(item=>{const option=document.createElement('option');option.value=item.id;option.textContent=item.name;option.dataset.initialView=item.default_view||'partial';option.dataset.sourceType=item.source_type;option.dataset.replayMode=String(Boolean(item.replay_mode));$('sample-select').append(option);});const sampleNote=()=>{const selected=$('sample-select').selectedOptions[0];$('sample-note').textContent=selected?.dataset.replayMode==='true'?'저장 분석 재생 · 실제 사진과 새 분석 아님':selected?.dataset.sourceType==='haccp_front_image'?'공공데이터 앞면 사진으로 조회해요.':'제조사 자료로 체험해요.';};$('sample-select').addEventListener('change',sampleNote);if(samples.length)sampleNote();else{$('sample-button').disabled=true;$('sample-note').textContent='예시가 없어요. 사진을 선택해 주세요.';}}catch(error){showError(error.message);}
  window.dispatchEvent(new Event('eyes-ready'));
}
window.EyesApp={api,profile,profileSummary,validateProfile,applyPreferences,savePreferences,reset,analyzeFile,speakText,stopSpeaking,get voiceState(){return voiceState;},get speechPurpose(){return currentSpeech?.purpose;},get speechRequestId(){return currentSpeech?.requestId;},get working(){return working;},get epoch(){return analysisEpoch;},get latest(){return latest;},preferences:()=>({...profile(),auto_voice:$('auto-voice').checked})};
window.addEventListener('eyes-account-changing',()=>{stopSpeaking();if($('guide-dialog').open)$('guide-dialog').close();});
window.addEventListener('pagehide',()=>endGuest());window.addEventListener('beforeunload',stopSpeaking);if(document.readyState==='complete')initialize();else window.addEventListener('DOMContentLoaded',initialize,{once:true});
