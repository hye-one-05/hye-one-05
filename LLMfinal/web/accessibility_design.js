/* Presentation preferences only. The same controls, result and media stay alive. */
(function(root){
 'use strict';
 const key='eyes-display-settings-v1',html=document.documentElement;
 let contrast='standard',textScale='100',dialog=null,returnTarget=null,observedNav=null,navObserver=null;
 try{const saved=JSON.parse(sessionStorage.getItem(key)||'{}');if(saved.contrast==='high')contrast='high';if(saved.textScale==='200')textScale='200';}catch{}
 const el=id=>document.getElementById(id);
 function reserveNavigation(){
  const nav=document.querySelector('.sidebar-nav');if(!nav)return;
  if(observedNav!==nav){observedNav=nav;navObserver?.disconnect();if(root.ResizeObserver){navObserver=new ResizeObserver(reserveNavigation);navObserver.observe(nav);}}
  const height=getComputedStyle(nav).position==='fixed'?Math.ceil(nav.getBoundingClientRect().height):0;
  const value=height+'px';if(html.style.getPropertyValue('--eyes-bottom-nav-height')!==value)html.style.setProperty('--eyes-bottom-nav-height',value);
 }
 function cameraIntro(){return root.EyesApp?.speechPurpose==='camera-intro'&&['speaking','queued','waiting'].includes(root.EyesApp.voiceState);}
 function describe(){return '보기 설정이에요. 현재 '+(contrast==='high'?'고대비 색상':'기본 색상')+', 글자 크기 '+textScale+'퍼센트예요. 색상과 글자 크기에서 원하는 버튼을 눌러 주세요. 선택됨 표시로 현재 설정을 확인할 수 있어요. 화면이 좁으면 내용 영역 안에서 위아래로 이동할 수 있어요. 닫기를 누르면 이전 화면으로 돌아가요.';}
 function announce(text){
  if(!root.EyesAccess?.automatic()||root.EyesProfileVoice?.listening||cameraIntro())return;
  if(root.EyesApp)root.EyesApp.speakText(text,{purpose:'display-settings'});else root.EyesWelcome?.announce(text);
 }
 function sync(){
  html.dataset.contrast=contrast;html.dataset.textScale=textScale;
  document.body?.classList.toggle('text-enlarged',textScale==='200'||parseFloat(getComputedStyle(html).fontSize)>20);
  reserveNavigation();
  if(!dialog)return;
  for(const button of dialog.querySelectorAll('[data-contrast-choice],[data-text-scale-choice]')){
   const selected=button.dataset.contrastChoice?button.dataset.contrastChoice===contrast:button.dataset.textScaleChoice===textScale;
   button.setAttribute('aria-pressed',String(selected));button.querySelector('[data-choice-state]').textContent=selected?'✓ 선택됨':'선택하기';
  }
  el('display-settings-current').textContent='현재: '+(contrast==='high'?'고대비':'기본 색상')+' · 글자 '+textScale+'%';
 }
 function select(changes,notify=true){
  if(['standard','high'].includes(changes.contrast))contrast=changes.contrast;
  if(['100','200'].includes(String(changes.textScale)))textScale=String(changes.textScale);
  sync();try{sessionStorage.setItem(key,JSON.stringify({contrast,textScale}));}catch{}
  root.dispatchEvent(new CustomEvent('eyes-display-settings-changed',{detail:{contrast,textScale}}));
  if(notify){const text=(contrast==='high'?'고대비':'기본 색상')+', 글자 '+textScale+'퍼센트로 표시해요.';el('display-settings-status').textContent=text;announce(text);}
 }
 function open(button){
  install();if(dialog.open)return;returnTarget=button||document.activeElement;el('display-settings-status').textContent='';sync();dialog.showModal();
  dialog.querySelector('[data-contrast-choice][aria-pressed="true"]').focus({preventScroll:true});
  if(!root.EyesApp)announce(describe());
 }
 function button(id=''){
  const node=document.createElement('button');node.type='button';if(id)node.id=id;
  node.className='button secondary display-settings-button';node.dataset.displaySettingsOpen='';
  node.textContent='보기';node.setAttribute('aria-label','보기 설정 열기');node.setAttribute('aria-haspopup','dialog');node.setAttribute('aria-controls','display-settings-dialog');
  node.addEventListener('click',()=>open(node));return node;
 }
 function addDialogButton(target){
  if(target===dialog||target.querySelector('[data-display-settings-open]'))return;
  const heading=target.querySelector(':scope>.modal-heading,:scope>.guide-heading');if(!heading)return;
  const host=heading.querySelector('.phone-dialog-tools')||heading;host.append(button());
 }
 function install(){
  if(!dialog){
   dialog=document.createElement('dialog');dialog.id='display-settings-dialog';dialog.setAttribute('aria-labelledby','display-settings-title');dialog.setAttribute('aria-describedby','display-settings-help');
   dialog.innerHTML='<div class="modal-heading"><h2 id="display-settings-title">보기 설정</h2><button id="display-settings-close" type="button" class="text-button">닫기</button></div><p id="display-settings-help">편하게 볼 수 있는 색상과 글자 크기를 골라 주세요.</p><p id="display-settings-current"></p><fieldset class="display-settings-group"><legend>색상</legend><div class="display-settings-options"><button type="button" class="button secondary" data-contrast-choice="standard"><strong>기본 색상</strong><span>흰 바탕 · 노란 포인트</span><span data-choice-state></span></button><button type="button" class="button secondary" data-contrast-choice="high"><strong>고대비</strong><span>검은 바탕 · 밝은 글자</span><span data-choice-state></span></button></div></fieldset><fieldset class="display-settings-group"><legend>글자 크기</legend><div class="display-settings-options"><button type="button" class="button secondary" data-text-scale-choice="100"><strong>기본 · 100%</strong><span data-choice-state></span></button><button type="button" class="button secondary" data-text-scale-choice="200"><strong>크게 · 200%</strong><span data-choice-state></span></button></div></fieldset><p class="display-settings-reader-note">TalkBack·VoiceOver를 사용한다면 ‘화면 중심으로 이용’을 선택해 앱 자동 음성과 겹치지 않게 할 수 있어요.</p><p id="display-settings-status" role="status" aria-live="polite" aria-atomic="true"></p>';
   document.body.append(dialog);el('display-settings-close').onclick=()=>dialog.close();
   dialog.querySelectorAll('[data-contrast-choice]').forEach(node=>node.onclick=()=>select({contrast:node.dataset.contrastChoice}));
   dialog.querySelectorAll('[data-text-scale-choice]').forEach(node=>node.onclick=()=>select({textScale:node.dataset.textScaleChoice}));
   dialog.addEventListener('close',()=>{
    if(root.EyesApp?.speechPurpose==='display-settings')root.EyesApp.stopSpeaking();
    else if(!root.EyesApp)root.EyesWelcome?.stop();
    const target=returnTarget;returnTarget=null;if(target?.isConnected&&!target.disabled&&target.getClientRects().length){target.focus({preventScroll:true});target.scrollIntoView({block:'nearest',inline:'nearest'});}
    root.dispatchEvent(new Event('eyes-display-settings-closed'));
   });
  }
  const host=document.querySelector('.topbar-actions')||document.querySelector('.entry-shell>header');
  if(host&&!el('display-settings-open'))host.append(button('display-settings-open'));
  document.querySelectorAll('dialog').forEach(addDialogButton);sync();
 }
 function start(){
  install();new MutationObserver(records=>{for(const record of records)for(const node of record.addedNodes){if(node.nodeType!==1)continue;if(node.matches('dialog'))addDialogButton(node);for(const target of node.querySelectorAll('dialog'))addDialogButton(target);}}).observe(document.body,{childList:true,subtree:true});
 }
 root.EyesDisplaySettings={open,select,sync,describe,cameraIntro,get contrast(){return contrast;},get textScale(){return textScale;}};
 html.dataset.contrast=contrast;html.dataset.textScale=textScale;
 root.addEventListener('eyes-ready',install);
 root.addEventListener('resize',reserveNavigation);root.addEventListener('eyes-preview-changed',reserveNavigation);
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();
})(window);
