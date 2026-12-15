(function(root){
 'use strict';
 const el=id=>document.getElementById(id);let profileDialog,evidenceDialog,speechDialog,pages=[],pageIndex=0;
 function closeProfile(){if(profileDialog?.open)profileDialog.close();}
 function showProfile(focus=true){if(!profileDialog)return;el('profile-editor-error').hidden=true;document.querySelector('.profile').classList.add('expanded');el('profile-toggle').setAttribute('aria-expanded','true');if(!profileDialog.open)profileDialog.showModal();root.setNavigation('nav-profile');if(focus)el('profile-display-name').focus();}
 function dialog(id,title){const node=document.createElement('dialog');node.id=id;node.setAttribute('aria-labelledby',id+'-title');const heading=document.createElement('div');heading.className='modal-heading';const h=document.createElement('h2');h.id=id+'-title';h.textContent=title;const button=document.createElement('button');button.type='button';button.className='text-button';button.id=id+'-close';button.textContent='닫기';button.onclick=()=>node.close();heading.append(h,button);node.append(heading);document.body.append(node);return node;}
 function sync(){
  const latest=root.EyesApp.latest;document.body.classList.toggle('has-result',Boolean(latest&&!el('result').hidden));document.body.classList.toggle('is-working',!el('busy').hidden);document.body.classList.toggle('has-file',!el('selected-file').hidden);
  if(latest){el('product-name').hidden=!latest.product_name;el('full-speech-open').hidden=false;}
 }
 function showSpeech(){
  const result=root.EyesApp.latest;if(!result)return;pages=[];let page='';
  for(const sentence of result.speech.split(/(?<=[.!?])\s+(?=[가-힣A-Z])/)){if(page&&page.length+sentence.length>230){pages.push(page);page='';}page+=(page?' ':'')+sentence;}
  if(page)pages.push(page);pageIndex=0;drawPage();el('speech-scope').textContent=result.source_scope_note||'';speechDialog.showModal();
 }
 function drawPage(announce=false){el('speech-page').textContent=pages[pageIndex]||'';el('speech-page-position').textContent=`${pageIndex+1} / ${pages.length}`;el('speech-page-prev').disabled=pageIndex===0;el('speech-page-next').disabled=pageIndex===pages.length-1;if(announce){el('speech-page').tabIndex=-1;el('speech-page').focus({preventScroll:true});if(root.EyesAccess?.automatic())root.EyesApp.speakText('전체 안내 '+(pageIndex+1)+'쪽, 모두 '+pages.length+'쪽이에요. '+el('speech-page').textContent);}}
 root.addEventListener('eyes-ready',()=>{
  document.body.classList.add('single-screen');document.querySelector('.empty-state')?.setAttribute('hidden','');
  const mainTitle=document.createElement('h1');mainTitle.className='sr-only';mainTitle.textContent='EYES 상품 확인';document.querySelector('main').prepend(mainTitle);
  profileDialog=dialog('profile-dialog','나의 프로필 설정');profileDialog.className='profile-editor';
  const profileError=document.createElement('p');profileError.id='profile-editor-error';profileError.setAttribute('role','alert');profileError.tabIndex=-1;profileError.hidden=true;profileDialog.append(profileError);
  const originalError=root.showError;root.showError=message=>{originalError(message);if(profileDialog.open){profileError.textContent=message;profileError.hidden=false;profileError.focus();}};
  const fields=el('profile-fields');profileDialog.append(fields);profileDialog.append(el('voice-profile-open'));
  profileDialog.addEventListener('close',()=>{if(!profileError.hidden)el('error').hidden=true;profileError.hidden=true;document.querySelector('.profile').classList.remove('expanded');el('profile-toggle').setAttribute('aria-expanded','false');root.setNavigation(root.EyesApp.latest?'nav-result':'nav-capture');});
  root.openProfile=showProfile;el('profile-toggle').onclick=()=>showProfile();el('profile-toggle').setAttribute('aria-controls','profile-dialog');el('profile-toggle').textContent='프로필 수정';
  const save=el('profile-register').onclick;el('profile-register').textContent='저장하고 닫기';el('profile-register').onclick=async()=>{const saved=await save?.();if(saved)closeProfile();};
  evidenceDialog=dialog('evidence-dialog','확인한 근거');evidenceDialog.append(el('vlm-processing-detail'),el('catalog-result-info'),el('evidence-list'),el('evidence-canvas'),document.querySelector('.result-footer'));
  const details=document.querySelector('.evidence-details');details.querySelector('p')?.remove();details.querySelector('summary').textContent='원재료·출처 자세히 보기';details.querySelector('summary').onclick=event=>{event.preventDefault();if(!evidenceDialog.open)evidenceDialog.showModal();};
  speechDialog=dialog('full-speech-dialog','전체 음성 안내 내용');speechDialog.addEventListener('close',()=>root.EyesApp.stopSpeaking());evidenceDialog.addEventListener('close',()=>root.EyesApp.stopSpeaking());const p=document.createElement('p');p.id='speech-page';p.setAttribute('aria-live','polite');const controls=document.createElement('div');controls.className='speech-pages';
  for(const [id,label,direction] of [['speech-page-prev','이전',-1],['speech-page-next','다음',1]]){const b=document.createElement('button');b.id=id;b.type='button';b.className='button secondary';b.textContent=label;b.setAttribute('aria-label','전체 안내 '+label+' 쪽');b.onclick=()=>{pageIndex+=direction;drawPage(true);};controls.append(b);}
  const position=document.createElement('span');position.id='speech-page-position';position.setAttribute('role','status');controls.insertBefore(position,controls.lastChild);const scope=document.createElement('p');scope.id='speech-scope';scope.className='small muted';speechDialog.append(p,controls,scope);
  const full=document.createElement('button');full.id='full-speech-open';full.type='button';full.className='button secondary';full.textContent='전체';full.setAttribute('aria-label','상품 안내 전체 보기');full.onclick=showSpeech;document.querySelector('.audio-controls').append(full);
  el('nav-capture').onclick=()=>{if(root.EyesApp.latest)root.EyesApp.reset();root.setNavigation('nav-capture');el('workspace').focus();};
  const observer=new MutationObserver(sync);for(const id of ['result','busy','selected-file'])observer.observe(el(id),{attributes:true,attributeFilter:['hidden']});sync();
  const textZoom=()=>document.body.classList.toggle('text-enlarged',parseFloat(getComputedStyle(document.documentElement).fontSize)>20);new MutationObserver(textZoom).observe(document.documentElement,{attributes:true,attributeFilter:['style']});textZoom();
 });
 root.addEventListener('eyes-account-changing',()=>{closeProfile();if(evidenceDialog?.open)evidenceDialog.close();if(speechDialog?.open)speechDialog.close();});
 root.EyesLayout={showProfile,closeProfile};
})(window);
