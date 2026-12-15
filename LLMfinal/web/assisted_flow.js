/* One user gesture starts the laptop's spoken shopping journey. */
(function(root){
 'use strict';
 const el=id=>document.getElementById(id),app=root.EyesApp;
 let active=false,pendingProfile=false,lastStage='',lastStageAt=0,profileReviewed=false,lastAnnouncement='',lastAnnouncementAt=0,profileNotice='';
 const enabled=()=>el('auto-voice').checked;
 function announce(text){if(!enabled()||!text||(text===lastAnnouncement&&Date.now()-lastAnnouncementAt<1500))return;lastAnnouncement=text;lastAnnouncementAt=Date.now();app.speakText(text);}
 function reviewed(){const p=app.profile();return profileReviewed||Boolean(root.EyesAccount?.user?.preferences?.profile_configured)||Boolean(p.allergens.length||p.avoid_ingredients.length||p.sugar_limit_g_per_100g!=null);}
 function resultSpeech(result){
  if(!active)return result.speech;
  if(result.front_candidates?.length)return '상품을 확정하지 못했습니다. '+result.front_candidates.map((x,i)=>(i+1)+'번, '+x.name+', '+x.quantity).join('. ')+'. 맛과 용량이 같은 상품을 선택하면 주의 성분을 안내합니다.';
  if(typeof root.EyesAccess?.resultControls==='function')return result.speech;
  const next=
   result.needs_additional_image?' 카메라로 추가 확인 버튼을 누르면 표시사항을 자동 촬영할 수 있습니다.':
   ' 다른 상품은 새 상품 확인 버튼으로 시작할 수 있습니다.';
  return result.speech+next;
 }
 function camera(){
  if(app.working)return;
  root.EyesCamera.open({auto:true});
 }
 function start(options={}){
  if(app.working||!root.EyesAccount?.ready)return;
  active=true;lastStage='';lastStageAt=0;
  if(root.EyesAccess)root.EyesAccess.sync();else if(!options.preserveVoice){el('auto-voice').checked=true;el('profile-auto-voice').checked=true;el('camera-guide-voice').checked=true;}
  if(app.savePreferences()===false){pendingProfile=true;el('profile-register').textContent='저장하고 촬영 시작';return;}
  if(!reviewed()){
   pendingProfile=true;root.EyesLayout.showProfile();
   if(!root.EyesAccess)announce('먼저 알레르기나 드시지 않는 성분을 등록해 주세요. 알레르기 항목을 선택하고, 기피 성분과 음성 설정은 다음 항목에서 바꿀 수 있습니다. 해당 항목이 없으면 그대로 저장해도 됩니다. 저장하고 시작을 누르면 카메라가 열립니다.');
   el('profile-register').textContent='저장하고 촬영 시작';
  }else camera();
 }
 root.EyesAssisted={start,resultSpeech,takeProfileNotice(){const text=profileNotice;profileNotice='';return text;},get active(){return active;}};
 root.addEventListener('eyes-ready',()=>{
  el('start-shopping').onclick=start;
  el('service-help').onclick=()=>root.EyesAccess?.overview(true);
  el('start-shopping').disabled=!root.EyesAccount?.ready;
  el('profile-dialog').addEventListener('close',()=>{
   el('profile-register').textContent='저장하고 닫기';
   if(pendingProfile){pendingProfile=false;announce('프로필 설정을 닫았습니다. 다시 시작하려면 상품 확인 시작을 눌러 주세요.');}
  });
  const observer=new MutationObserver(()=>{
   if(!enabled())return;
   if(el('voice-profile-dialog').open){
    if(el('voice-profile-status').dataset.silentAnnouncement===el('voice-profile-status').textContent)return;
    if(el('voice-profile-start').disabled)return; // Do not feed TTS back into the microphone.
    const proposal=el('voice-profile-preview').textContent;
    announce(proposal||el('voice-profile-status').textContent);
   }else if(el('account-dialog').open)announce(el('account-status').textContent);
   else if(el('profile-dialog').open){const message=el('profile-save-status').textContent;if(/^계정에 저장(?:하고|했습니다)/.test(message))return;if(!pendingProfile||/못|실패|않았/.test(message))announce(message);}
  });
  for(const id of ['profile-save-status','account-status','voice-profile-status','voice-profile-preview'])observer.observe(el(id),{childList:true,subtree:true,characterData:true});
  observer.observe(el('voice-profile-start'),{attributes:true,attributeFilter:['disabled']});
 });
 root.addEventListener('eyes-session-ready',()=>{if(!app.working)el('start-shopping').disabled=false;const query=new URLSearchParams(location.search);if(query.has('guest')||query.has('resume')){history.replaceState(null,'','/shop');setTimeout(()=>start({preserveVoice:true}),0);}});
 root.addEventListener('eyes-profile-saved',()=>{
  profileReviewed=true;
  if(!pendingProfile)return;
  profileNotice='프로필 설정을 저장했어요. '+(root.EyesAccess?.summary()||'');
  pendingProfile=false;
  setTimeout(()=>{if(active&&!el('profile-dialog').open)camera();},0);
 });
 root.addEventListener('eyes-analysis-busy',event=>{
  if(!enabled())return;
  if(event.detail.busy){lastStageAt=Date.now();announce('상품 정보를 확인하고 있어요.');}
 });
 root.addEventListener('eyes-analysis-stage',event=>{
  if(!enabled()||!app.working||lastStage===event.detail.message||Date.now()-lastStageAt<6500)return;
  lastStage=event.detail.message;lastStageAt=Date.now();announce(lastStage);
 });
 root.addEventListener('eyes-service-error',event=>announce(event.detail.message));
 root.addEventListener('eyes-account-changing',()=>{active=false;pendingProfile=false;profileReviewed=false;profileNotice='';});
 root.addEventListener('pagehide',()=>{active=false;pendingProfile=false;});
})(window);
