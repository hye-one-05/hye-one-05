/* Spoken navigation complements native controls; no microphone is opened here. */
(function(root){
 'use strict';
 const key='eyes-access-mode';let mode='screen',keyboardAt=0,navigationKey='',guideTimer=null,focusTimer=null,pendingFocus=null;const modalOrder=[];
 try{if(sessionStorage.getItem(key)==='voice')mode='voice';}catch{}
 const el=id=>document.getElementById(id),automatic=()=>mode==='voice';
 const visible=node=>Boolean(node&&node.getClientRects().length&&!node.closest('[hidden],[inert]'));
 const listening=()=>root.EyesProfileVoice?.listening===true;
 const opened=()=>document.activeElement?.closest('dialog[open]')||modalOrder.filter(dialog=>dialog.open).at(-1)||Array.from(document.querySelectorAll('dialog[open]')).at(-1);
 function position(node){
  if(!visible(node))return '';
  const b=node.getBoundingClientRect(),frame=root.EyesPhonePreview?.active?root.EyesPhonePreview.rect:null;
  const bounds=frame&&frame.width>0&&frame.height>0?frame:{left:0,top:0,width:innerWidth,height:innerHeight};
  const x=(b.left+b.width/2-bounds.left)/bounds.width,y=(b.top+b.height/2-bounds.top)/bounds.height;
  return '화면 '+(y<.34?'위쪽':y>.67?'아래쪽':'중간')+' '+(x<.34?'왼편':x>.67?'오른편':'가운데');
 }
 function name(node){return (node?.getAttribute('aria-label')||Array.from(node?.labels||[]).map(x=>x.textContent).join(' ')||node?.innerText||'').replace(/\s+/g,' ').trim().slice(0,140);}
 function control(node,brief=false){
  if(!visible(node)||node.disabled)return '';
  const label=name(node);if(brief)return position(node)+'의 '+label+' '+(node.matches('select')?'선택 목록':node.matches('input,textarea')?'입력칸':'버튼')+'입니다.';
  let role='버튼',action='버튼을 눌러 실행해 주세요.',state='';
  if(node.matches('input[type=checkbox]')){role='선택 항목';state=node.checked?'현재 선택되어 있어요.':'현재 선택하지 않았어요.';action='항목을 다시 누르면 선택을 바꿀 수 있어요.';}
  else if(node.matches('[role=tab]')){role='설정 탭';state=node.getAttribute('aria-selected')==='true'?'현재 열려 있어요.':'';action='열어볼 설정 이름을 눌러 주세요.';}
  else if(node.matches('input,textarea')){
   role='입력칸';
   if(node.type==='password'){state=node.value?'비밀번호가 입력되어 있어요. 내용은 읽지 않아요.':'아직 비밀번호를 입력하지 않았어요.';action='입력칸을 눌러 비밀번호를 입력해 주세요.';}
   else{state=node.value?'현재 입력한 내용은 '+node.value.slice(0,120)+'입니다.':'아직 입력한 내용이 없어요.';action='입력칸을 눌러 내용을 입력해 주세요.';}
  }else if(node.matches('select')){role='선택 목록';state='현재 '+(node.selectedOptions?.[0]?.textContent||'미선택')+'입니다.';action='목록을 열어 원하는 항목을 선택해 주세요.';}
  else if(node.matches('a'))role='링크';
  else if(node.matches('summary')){role='상세 정보';action='누르면 자세한 정보를 열거나 닫을 수 있어요.';}
  if(node.id==='profile-register')action='저장 버튼을 눌러 설정을 적용해 주세요.';
  if(node.id==='camera-capture')action='촬영하고 확인 버튼을 눌러 사진을 확인해 주세요.';
  const invalid=node.getAttribute('aria-invalid')==='true'?' 입력 내용을 다시 확인해 주세요.':'';
  return label+' '+role+'입니다. '+state+' '+action+' '+position(node)+'에 있어요.'+invalid;
 }
 function controls(ids){return ids.map(id=>control(typeof id==='string'?el(id):id,true)).filter(Boolean).join(' ');}
 function speak(text,force=false,purpose='guide'){
  if((automatic()||force)&&text&&!listening())return root.EyesApp?.speakText(text,{purpose});
  return false;
 }
 function shortcuts(){return '탭 키로 다음 항목, 쉬프트와 탭 키로 이전 항목으로 이동해요. 버튼은 엔터, 선택 항목은 스페이스로 조작해요. 알트와 쉬프트를 누른 채 H는 현재 화면 설명, R은 안내 다시 듣기, S는 음성 중지예요. 열린 창은 이스케이프 키로 닫을 수 있어요.';}
 function pointerHelp(){return '버튼을 터치하거나 마우스로 눌러 선택해 주세요. 열린 창을 닫으려면 창의 닫기 버튼을 눌러 주세요.';}
 function summary(){
  const p=root.EyesApp?.profile();if(!p)return '';
  const sugar=el('sugar-limit')?.value.trim(),validSugar=sugar!==''&&Number.isFinite(Number(sugar))&&Number(sugar)>=0&&Number(sugar)<=100;
  return '현재 선택한 알레르기는 '+(p.allergens.length?p.allergens.join(', ')+'입니다. ':'없어요. ')+
   '기피 성분은 '+(p.avoid_ingredients.length?p.avoid_ingredients.join(', ')+'입니다. ':'아직 없어요. ')+
   (p.sugar_limit_g_per_100g!=null?(validSugar?'당류 기준은 100그램당 '+p.sugar_limit_g_per_100g+'그램이에요. ':'당류 기준값을 아직 올바르게 입력하지 않았어요. '):'당류 기준은 사용하지 않아요. ');
 }
 function sync(){
  document.documentElement.dataset.accessMode=mode;
  for(const id of ['auto-voice','profile-auto-voice','camera-auto-voice','camera-guide-voice'])if(el(id))el(id).checked=automatic();
  const toggle=el('access-mode-toggle');if(toggle){toggle.textContent=automatic()?'음성 중심':'화면 중심';toggle.setAttribute('aria-label','안내 방식 변경, 현재 '+toggle.textContent);}
  for(const button of document.querySelectorAll('#access-mode-dialog [data-access-mode]'))button.setAttribute('aria-pressed',String(button.dataset.accessMode===mode));
 }
 function select(next){
  if(!['voice','screen'].includes(next))return;
  clearTimeout(guideTimer);clearTimeout(focusTimer);mode=next;
  try{sessionStorage.setItem(key,mode);}catch{}
  root.EyesApp?.stopSpeaking();sync();root.dispatchEvent(new CustomEvent('eyes-access-mode-changed',{detail:{mode}}));
 }
 function profileGuide(){
  const current=document.querySelector('#profile-dialog [role=tab][aria-selected=true]')?.textContent||'알레르기';
  const detail=current.includes('기피')?'기피 성분은 쉼표로 나누어 입력해요. 당류 수치도 확인하기를 선택하면 기준값 입력칸이 나타나요.':current.includes('음성')?'이름은 선택 사항이에요. 설명 길이를 정하고, 프로필을 말로 입력할 수도 있어요.':'알레르기 목록에서 필요한 성분을 눌러 선택해 주세요. 여러 개 선택할 수 있고, 다시 누르면 선택을 해제해요. 해당 사항이 없으면 그대로 진행해도 돼요.';
  const error=visible(el('profile-editor-error'))?el('profile-editor-error').textContent+' ':'';
  return '프로필 설정 화면입니다. '+error+summary()+'지금은 '+current+' 탭이에요. '+detail+' 화면 위쪽의 알레르기, 기피·당류, 음성·이름 제목을 누르면 설정을 바꿀 수 있어요. 마치면 '+name(el('profile-register'))+' 버튼을 눌러 주세요. '+controls(['voice-profile-open','profile-register','profile-dialog-close']);
 }
 function cameraControls(detailed=false){
  if(detailed)return '촬영하고 확인을 누르면 사진을 확인해요. 고정하면 자동 확인을 켜면 글자가 읽히고 안정됐을 때 한 번 촬영해요. '+controls(['camera-device','camera-retry','camera-capture','camera-auto','camera-repeat-guide','camera-fallback','camera-close']);
  if(el('camera-capture')?.disabled)return controls(['camera-retry','camera-device','camera-fallback','camera-close']);
  return controls(['camera-capture','camera-close'])+' 자세한 조작은 '+name(el('camera-repeat-guide'))+' 버튼을 눌러 주세요.';
 }
 function resultControls(){
  return '결과 화면입니다. '+controls(['speak','stop','additional-camera','top-new-analysis']);
 }
 function candidateGuide(){
  const candidates=root.EyesApp?.latest?.front_candidates||[];
  if(!candidates.length)return '';
  return '상품 후보 '+candidates.length+'개를 찾았어요. 아직 상품을 확정하지 않았어요. '+candidates.map((x,i)=>(i+1)+'번, '+x.name+', '+x.quantity).join('. ')+'. '+
   (visible(el('front-vlm-note'))?el('front-vlm-note').textContent+' ':'')+
   '제품명과 맛, 용량이 맞는 상품 버튼을 눌러 선택해 주세요. '+
   (visible(el('front-refine'))?'같은 사진으로 더 찾으려면 정밀하게 다시 찾기를 눌러 주세요. ':'')+
   '맞는 상품이 없으면 목록에 없음, 표시 촬영 버튼을 눌러 주세요. '+controls(['front-refine','front-candidates-none','front-candidates-close']);
 }
 function describeDialog(dialog,detailed=false){
  if(!visible(dialog)||!dialog.open)return '';
  if(dialog.id==='profile-dialog')return profileGuide();
  if(dialog.id==='display-settings-dialog')return root.EyesDisplaySettings?.describe?.()||'색상과 글자 크기를 선택하는 보기 설정이에요.';
  if(dialog.id==='camera-dialog')return '카메라 촬영 화면입니다. '+el('camera-description').textContent+' '+el('camera-status').textContent+' '+cameraControls(detailed);
  if(dialog.id==='front-candidates-dialog')return candidateGuide();
  if(dialog.id==='voice-profile-dialog'){
   const preview=el('voice-profile-preview').textContent.trim(),status=el('voice-profile-status').textContent.trim();
   return '프로필을 말로 입력하는 창이에요. 현재 항목은 '+el('voice-profile-field').selectedOptions[0].textContent+'예요. '+
    (preview?'확인할 변경 내용입니다. '+preview+' 아직 적용 전이에요. 맞게 인식됐다면 확인하고 적용 버튼을 눌러 주세요. ':status?status+' ':'')+
    el('voice-profile-example').textContent+' 말하기 시작을 누를 때만 마이크가 켜져요. 창을 닫으려면 취소하고 닫기 버튼을 눌러 주세요. '+controls(['voice-profile-start','voice-profile-check','voice-profile-apply','voice-profile-close']);
  }
  if(dialog.id==='warnings-details-dialog')return root.EyesResultDetails?.detailsSpeech?.()||'주의사항 전체 내용이에요. 닫기 버튼을 누르면 결과 화면으로 돌아가요.';
  if(dialog.id==='full-speech-dialog')return '전체 안내 내용입니다. '+el('speech-page-position').textContent+'쪽. '+el('speech-page').textContent+' '+controls(['speech-page-prev','speech-page-next','full-speech-dialog-close']);
  if(dialog.id==='evidence-dialog'){
   const quotes=Array.from(el('evidence-list').querySelectorAll('.evidence-item')).slice(0,3).map(x=>x.innerText.replace(/\s+/g,' ')).join('. ');
   return '확인한 근거 창이에요. 상품 DB 출처와 사진에서 읽은 문구를 구분해 안내해요. '+(el('vlm-processing-detail').hidden?'':el('vlm-processing-detail').innerText)+' '+(el('catalog-result-info').hidden?'':el('catalog-result-info').innerText)+' '+quotes.slice(0,1400)+' 더 긴 문구는 창 안의 내용을 위아래로 이동해 확인할 수 있어요. 닫기 버튼을 누르면 결과 화면으로 돌아가요.';
  }
  if(dialog.id==='account-dialog')return '계정 화면이에요. '+(root.EyesAccount?.user?'로그인되어 있어요. 로그아웃하거나 창을 닫을 수 있어요.':el('account-register-tab').getAttribute('aria-pressed')==='true'?'회원가입입니다. 아이디, 이름, 비밀번호, 비밀번호 확인 순서로 입력해 주세요.':'로그인입니다. 아이디와 비밀번호를 입력하고 로그인 버튼을 눌러 주세요.')+' 비밀번호 내용은 읽지 않아요. '+controls(['account-submit','account-logout','account-close']);
  if(dialog.id==='guide-dialog')return '촬영과 음성 안내 창이에요. 상품 글자가 있는 면을 카메라 렌즈 쪽으로 향하게 해 주세요. 밝은 곳에서 렌즈를 가리지 않고 잠시 고정해요. '+el('device-voice-status').textContent+' '+controls(['voice-test','voice-test-stop'])+' '+pointerHelp();
  return (dialog.querySelector('h2,h1')?.textContent||'안내')+' 화면이에요. '+controls(Array.from(dialog.querySelectorAll('button,input:not([type=hidden]),select,a')).filter(visible))+' '+pointerHelp();
 }
 function overview(force=false){
  if(!root.EyesApp||(!automatic()&&!force))return;
  if(listening())root.EyesProfileVoice.cancel();
  const dialog=opened();if(dialog)return speak(describeDialog(dialog,force),force,dialog.id==='camera-dialog'?'camera-intro':dialog.id==='display-settings-dialog'?'display-settings':'guide');
  if(root.EyesApp.working)return speak(el('analysis-stage').textContent+' '+el('analysis-wait-note').textContent+' '+controls(['analysis-progress-speak','analysis-progress-stop']),force,'progress');
  if(visible(el('error')))return speak('오류 안내입니다. '+el('error').textContent+' '+controls(['recover-analysis','retry-analysis','camera-button','file-button','start-shopping'])+' 이용할 버튼을 눌러 주세요.',force);
  if(root.EyesApp.latest)return speak(root.EyesApp.latest.speech+' '+resultControls(),force,'result');
  speak('상품 확인 화면이에요. '+summary()+'상품 확인 시작을 누르면 프로필 확인 뒤 카메라로 이어져요. '+controls(['start-shopping','nav-profile','camera-button','file-button'])+' '+pointerHelp(),force);
 }
 function repeat(){
  if(listening()){
   if(root.EyesPhonePreview?.stop)root.EyesPhonePreview.stop();else root.EyesProfileVoice.cancel();
  }
  // Rebuild from current state: layout, focus and save notices are not content.
  overview(true);
 }
 function focusGuide(node){
  if(!visible(node)||node!==document.activeElement||!automatic()||listening())return;
  // Do not let a focus hint cancel the required camera introduction.
  if(root.EyesApp?.speechPurpose==='camera-intro'&&['speaking','queued','waiting'].includes(root.EyesApp.voiceState)){pendingFocus=node;return;}
  const text=control(node);if(root.EyesApp)speak(text,false,'focus');else root.dispatchEvent(new CustomEvent('eyes-access-focus',{detail:{text}}));
 }
 function laterGuide(dialog){clearTimeout(guideTimer);guideTimer=setTimeout(()=>{if(dialog.id==='display-settings-dialog'&&root.EyesDisplaySettings?.cameraIntro())return;if(automatic()&&dialog.open)speak(describeDialog(dialog),false,dialog.id==='display-settings-dialog'?'display-settings':'guide');},140);}
 function install(){
  const host=document.querySelector('.topbar-actions');
  if(host&&!el('access-mode-toggle')){
   const toggle=document.createElement('button');toggle.id='access-mode-toggle';toggle.type='button';toggle.className='button secondary';toggle.setAttribute('aria-controls','access-mode-dialog');host.prepend(toggle);
   const dialog=document.createElement('dialog');dialog.id='access-mode-dialog';dialog.setAttribute('aria-labelledby','access-mode-title');
   dialog.innerHTML='<div class="modal-heading"><h2 id="access-mode-title">안내 방식</h2><button id="access-mode-close" type="button" class="text-button">닫기</button></div><div class="access-mode-options"><button type="button" class="button secondary" data-access-mode="voice"><strong>음성 중심으로 이용</strong><span>현재 화면과 버튼 사용법을 자동으로 안내해요.</span></button><button type="button" class="button secondary" data-access-mode="screen"><strong>화면 중심으로 이용</strong><span>듣기를 요청할 때만 읽어드려요.</span></button></div>';
   document.body.append(dialog);toggle.onclick=()=>dialog.showModal();el('access-mode-close').onclick=()=>dialog.close();
   dialog.querySelectorAll('[data-access-mode]').forEach(b=>b.onclick=()=>{select(b.dataset.accessMode);dialog.close();if(automatic())setTimeout(overview,160);});
  }
  for(const [id,keys] of [['service-help','Alt+Shift+H'],['profile-register','Control+Enter'],['camera-capture','Control+Enter']])el(id)?.setAttribute('aria-keyshortcuts',keys);
  if(host&&!el('keyboard-help')){const p=document.createElement('p');p.id='keyboard-help';p.className='sr-only';p.textContent=pointerHelp();(document.querySelector('main')||document.body).append(p);}
  sync();
  new MutationObserver(records=>{for(const record of records){const dialog=record.target;if(!dialog.matches?.('dialog'))continue;const index=modalOrder.indexOf(dialog);if(!dialog.open){if(index>=0)modalOrder.splice(index,1);continue;}if(index<0)modalOrder.push(dialog);if(['camera-dialog','front-candidates-dialog'].includes(dialog.id))continue;laterGuide(dialog);}}).observe(document.body,{attributes:true,attributeFilter:['open'],subtree:true});
  el('full-speech-dialog')?.addEventListener('close',()=>root.EyesApp?.stopSpeaking());
 }
 document.addEventListener('keydown',event=>{
  if(['Tab','ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key)){keyboardAt=Date.now();navigationKey=event.key;}
  if(!root.EyesApp||event.defaultPrevented||event.isComposing||event.repeat)return;
  if(event.altKey&&event.shiftKey&&!event.ctrlKey&&!event.metaKey){
   const code=event.code||'Key'+event.key.toUpperCase();if(!['KeyH','KeyR','KeyS'].includes(code))return;event.preventDefault();
   if(code==='KeyH')overview(true);else if(code==='KeyR')repeat();else{if(listening())root.EyesProfileVoice.cancel();root.EyesApp.stopSpeaking();}return;
  }
  const dialog=opened();
  if(event.ctrlKey&&!event.altKey&&!event.shiftKey&&!event.metaKey&&event.key==='Enter'){
   const target=dialog?.id==='profile-dialog'?el('profile-register'):dialog?.id==='camera-dialog'?el('camera-capture'):null;
   if(target&&visible(target)&&!target.disabled){event.preventDefault();target.click();}return;
  }
  if(dialog?.id!=='front-candidates-dialog'||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||root.EyesApp.working)return;
  const buttons=[...el('front-candidates-list').querySelectorAll('button'),el('front-refine'),el('front-candidates-none')].filter(x=>visible(x)&&!x.disabled);
  if(/^[1-9]$/.test(event.key)){const target=el('front-candidates-list').children[Number(event.key)-1];if(target&&!target.disabled){event.preventDefault();target.click();}return;}
  const current=buttons.indexOf(document.activeElement);let next;
  if(event.key==='ArrowDown')next=(current+1)%buttons.length;else if(event.key==='ArrowUp')next=(current-1+buttons.length)%buttons.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=buttons.length-1;else return;
  if(buttons[next]){event.preventDefault();buttons[next].focus();}
 },true);
 document.addEventListener('focusin',event=>{
  const node=event.target;if(!automatic()||Date.now()-keyboardAt>700||!node.matches('button,input,select,textarea,a,summary,[role=tab]')||listening())return;
  if(node.matches('[role=tab]')&&navigationKey.startsWith('Arrow'))return;
  clearTimeout(focusTimer);focusTimer=setTimeout(()=>focusGuide(node),85);
 });
 document.addEventListener('change',event=>{
  const node=event.target;if(!automatic()||listening())return;
  if(node.matches('#allergen-options input[type=checkbox]'))speak(name(node)+(node.checked?' 선택했습니다.':' 선택을 해제했습니다.')+' 현재 '+root.EyesApp.profile().allergens.length+'개를 선택했어요.');
  if(node.id==='sugar-enabled')speak(node.checked?'당류 확인을 선택했어요. 나타난 기준값 입력칸을 눌러 100그램당 기준을 입력해 주세요.':'당류 확인을 해제했어요.');
 });
 document.addEventListener('invalid',event=>{
  const node=event.target;if(!automatic()||!root.EyesApp||!node.matches('input,textarea,select'))return;
  const message=node.validity.valueMissing?name(node)+' 입력이 필요해요.':node.id==='account-username'?'아이디는 영문, 숫자, 밑줄을 사용해 3자에서 24자로 입력해 주세요.':'입력한 내용을 다시 확인해 주세요.';
  speak(message+' 현재 입력칸에서 고친 뒤 다음 입력칸을 눌러 주세요.');
 },true);
 root.addEventListener('eyes-speech-state',event=>{if(event.detail.state==='ended'&&pendingFocus){const node=pendingFocus;pendingFocus=null;setTimeout(()=>focusGuide(node),0);}});
 root.addEventListener('eyes-session-ready',()=>{sync();if(!new URLSearchParams(location.search).has('resume')&&!new URLSearchParams(location.search).has('guest'))setTimeout(overview,200);});
 root.addEventListener('eyes-ready',sync);
 root.addEventListener('eyes-file-selected',()=>speak('사진을 선택했어요. 이 사진 확인하기 버튼을 눌러 분석을 시작해 주세요. 다른 사진을 고르려면 선택 취소 버튼을 눌러 주세요.'));
 root.addEventListener('eyes-reset',()=>setTimeout(()=>{if(!opened()&&!root.EyesApp?.working)overview();},180));
 root.addEventListener('eyes-microphone-started',()=>{clearTimeout(guideTimer);clearTimeout(focusTimer);pendingFocus=null;});
 root.EyesAccess={automatic,select,sync,position,control,controls,profileGuide,cameraControls,resultControls,candidateGuide,summary,shortcuts,pointerHelp,overview,repeat,get mode(){return mode;}};
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',install,{once:true});else install();
})(window);
