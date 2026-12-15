/* A layout preview of the same page: no iframe, second app, or device request. */
(function(root){
 'use strict';
 const key='eyes-phone-preview',html=document.documentElement;
 const icons={phone:'<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M10 5h4M11 19h2"/>',desktop:'<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',repeat:'<path d="M4 10a8 8 0 1 1 1 8M4 4v6h6"/>',stop:'<rect x="5" y="5" width="14" height="14" rx="2"/>'};
 let active=false,rect=null,resizeTimer=null;
 try{active=sessionStorage.getItem(key)==='1';}catch{}
 function icon(type){return '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+icons[type]+'</svg>';}
 function geometry(){
  const width=Math.max(1,Math.min(390,root.innerWidth-24));
  const height=Math.max(1,Math.min(820,root.innerHeight-(root.innerHeight>560?88:24)));
  const left=(root.innerWidth-width)/2,top=(root.innerHeight-height)/2;
  rect={left,top,width,height,right:left+width,bottom:top+height};
  for(const [name,value] of Object.entries({width,height,left,top,bottom:root.innerHeight-top-height}))html.style.setProperty('--phone-'+name,value+'px');
 }
 function repeat(){if(root.EyesApp)root.EyesAccess?.repeat();else root.EyesWelcome?.repeat();}
 function stop(){
  if(root.EyesProfileVoice?.listening){
   root.EyesProfileVoice.cancel();
   const status=document.getElementById('voice-profile-status');
   if(status){const message='음성 입력과 안내를 멈췄어요. 다시 말하려면 말하기 시작 버튼을 눌러 주세요.';status.dataset.silentAnnouncement=message;status.textContent=message;}
  }
  if(root.EyesApp){root.EyesApp.stopSpeaking();const note=document.getElementById('voice-note');if(note)note.textContent='음성 안내를 멈췄어요.';}else root.EyesWelcome?.stop();
 }
 function sync(){
  for(const button of document.querySelectorAll('[data-phone-preview-toggle]')){
   button.dataset.phonePreviewActive=String(active);
   button.setAttribute('aria-label',active?'PC 화면':'휴대폰 미리보기');
   button.title=active?'PC 화면으로 돌아가기':'휴대폰 미리보기';
   button.innerHTML=icon(active?'desktop':'phone')+'<span class="phone-view-label">'+(active?'PC 화면':'휴대폰 미리보기')+'</span>';
  }
 }
 function select(next,announce=true){
  active=Boolean(next);geometry();html.classList.toggle('phone-preview',active);
  try{if(active)sessionStorage.setItem(key,'1');else sessionStorage.removeItem(key);}catch{}
  sync();
  const status=document.getElementById('view-preview-status');
  const text=active?'휴대폰 미리보기로 바꿨어요. 같은 화면에서 버튼을 눌러 계속 이용할 수 있어요.':'PC 화면으로 돌아왔어요. 입력한 내용과 확인 결과는 그대로예요.';
  if(status)status.textContent=announce?text:'';
  root.dispatchEvent(new CustomEvent('eyes-preview-changed',{detail:{active,rect}}));
  // A view switch must not interrupt required camera instructions or listening.
  if(announce&&root.EyesAccess?.automatic()&&root.EyesApp&&root.EyesApp.speechPurpose!=='camera-intro')root.EyesApp.speakText(text,{purpose:'view-change'});
 }
 function toggleButton(id){
  const button=document.createElement('button');if(id)button.id=id;
  button.type='button';button.className='button secondary phone-view-toggle';button.dataset.phonePreviewToggle='';
  button.addEventListener('click',()=>select(!active));return button;
 }
 function audioButton(action,id){
  const button=document.createElement('button');if(id)button.id=id;
  button.type='button';button.className='button secondary view-audio-control';
  const label=action==='repeat'?'안내 다시 듣기':'음성 중지';button.setAttribute('aria-label',label);button.title=label;button.innerHTML=icon(action);
  button.addEventListener('click',action==='repeat'?repeat:stop);return button;
 }
 function dialogTools(dialog){
  if(dialog.querySelector('.phone-dialog-tools'))return;
  let heading=dialog.querySelector(':scope > .modal-heading,:scope > .guide-heading');
  if(!heading){const title=dialog.querySelector(':scope > h1,:scope > h2');if(!title)return;heading=document.createElement('div');heading.className='modal-heading';dialog.insertBefore(heading,title);heading.append(title);}
  const tools=document.createElement('div');tools.className='phone-dialog-tools';tools.setAttribute('role','group');tools.setAttribute('aria-label','화면과 음성 조작');
  tools.append(toggleButton(),audioButton('repeat'),audioButton('stop'));
  const close=heading.querySelector('button');heading.insertBefore(tools,close||null);
 }
 function install(){
  const host=document.querySelector('.topbar-actions')||document.querySelector('.entry-shell > header');
  if(host&&!document.getElementById('phone-preview-toggle')){
   host.append(toggleButton('phone-preview-toggle'),audioButton('repeat','view-repeat-guide'),audioButton('stop','view-stop-voice'));
   const status=document.createElement('p');status.id='view-preview-status';status.className='sr-only';status.setAttribute('role','status');status.setAttribute('aria-live','polite');(document.querySelector('main')||document.body).append(status);
  }
  document.querySelectorAll('dialog').forEach(dialogTools);sync();
 }
 function start(){
  install();select(active,false);
  new MutationObserver(records=>{let added=false;for(const record of records)for(const node of record.addedNodes){if(node.nodeType!==1)continue;if(node.matches('dialog')){dialogTools(node);added=true;}for(const dialog of node.querySelectorAll('dialog')){dialogTools(dialog);added=true;}}if(added)sync();}).observe(document.body,{childList:true,subtree:true});
 }
 root.EyesPhonePreview={select,repeat,stop,get active(){return active;},get rect(){return rect;}};
 root.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(geometry,60);});
 root.addEventListener('eyes-ready',install);
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();
})(window);
