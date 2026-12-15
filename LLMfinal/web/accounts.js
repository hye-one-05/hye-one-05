(function(){
 'use strict';
 const el=id=>document.getElementById(id),app=window.EyesApp;
 let user=null,mode='login',revision=0,saveTimer=null,saveChain=Promise.resolve(),authBusy=false,guestName='',ready=false;
 const channel='BroadcastChannel' in window?new BroadcastChannel('eyes-account-session'):null;
 function guestPreferences(){return {allergens:[],auto_voice:true};}
 function readGuestName(){return '';}
 function status(text){if(el('profile-save-status').textContent!==text)el('profile-save-status').textContent=text;}
 function refreshIdentity(){
  el('admin-entry').hidden=user?.role!=='admin';
  const name=user?.display_name||guestName;
  el('side-name').textContent=name==='내 프로필'?'내 프로필':name?`${name}님의 프로필`:'게스트';el('side-conditions').textContent=app.profileSummary();
  el('profile-title').textContent=name&&name!=='내 프로필'?`${name}님의 확인 항목`:'나의 확인 항목';
  el('side-account-state').textContent=user?`@${user.username}`:(name?'게스트 프로필':'');
  el('profile-initial').hidden=!name;el('profile-initial').textContent=Array.from(name)[0]||'';document.querySelector('.eyes-avatar').classList.toggle('named',Boolean(name));
  el('account-open').textContent=user?'내 계정 · 로그아웃':'회원가입 · 로그인';
  el('account-open').setAttribute('aria-label',el('account-open').textContent+(user?` · ${name}님`:''));
 }
 function changeUser(next,reset=true){
  revision++;clearTimeout(saveTimer);window.dispatchEvent(new Event('eyes-account-changing'));if(reset)app.reset();
  user=next;guestName=readGuestName();app.applyPreferences(user?.preferences||guestPreferences());el('profile-display-name').value=user?.display_name||guestName;
  status(user?'계정의 프로필을 불러왔어요.':'이번 이용에만 적용해요. 창을 닫으면 저장하지 않아요.');refreshIdentity();renderDialog();
 }
 function renderDialog(){el('account-signed-in').hidden=!user;el('account-auth').hidden=Boolean(user);el('account-current-name').textContent=user?`${user.display_name}님 · @${user.username}`:'';}
 function setMode(next){
  mode=next;const register=mode==='register';el('account-registration').hidden=!register;el('account-confirmation').hidden=!register;
  el('account-name').required=register;el('account-confirm').required=register;el('account-password').minLength=register?10:1;el('account-password').autocomplete=register?'new-password':'current-password';
  el('account-submit').textContent=register?'회원가입하고 시작':'로그인';
  for(const [id,on] of [['account-login-tab',!register],['account-register-tab',register]]){el(id).setAttribute('aria-pressed',String(on));el(id).className='button '+(on?'primary':'secondary');}
  clearPasswords();el('account-status').textContent='';
 }
 function clearPasswords(){el('account-password').value='';el('account-confirm').value='';}
 function lockAuth(value){authBusy=value;el('account-dialog').querySelectorAll('button,input').forEach(x=>{if(!x.closest('.phone-dialog-tools')&&!x.matches('[data-display-settings-open]'))x.disabled=value;});}
 async function refreshSession(){try{changeUser((await app.api('/api/account/me')).user);}catch{status('계정 연결을 확인하지 못했어요. 다시 로그인해 주세요.');}}
 function scheduleSave(){
  if(!user)return;const current=revision;clearTimeout(saveTimer);status('계정에 저장하고 있어요…');
  saveTimer=setTimeout(()=>enqueueSave(current).catch(()=>{}),450);
 }
 function enqueueSave(current=revision,configured=false){
  if(!user||current!==revision)return Promise.resolve();
  const payload={account_id:user.id,display_name:el('profile-display-name').value.trim()||user.display_name,preferences:{...app.preferences(),profile_configured:configured||Boolean(user.preferences.profile_configured)}};
  const execute=async()=>{
   if(current!==revision)return;
   try{const response=await app.api('/api/account/profile',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    if(current===revision){user=response.user;refreshIdentity();status('계정에 저장했습니다.');}
   }catch(error){if(current===revision){status(error.message+' 현재 변경은 저장되지 않았어요.');if(error.status===401||error.status===409)await refreshSession();}throw error;}
  };
  saveChain=saveChain.catch(()=>{}).then(execute);return saveChain;
 }
 async function saveProfile(){
  if(!app.validateProfile())return false;
  const name=el('profile-display-name').value.trim()||user?.display_name||'내 프로필';
  clearTimeout(saveTimer);
  if(user){try{await enqueueSave(revision,true);window.dispatchEvent(new Event('eyes-profile-saved'));return true;}catch{return false;}}
  guestName=name;el('profile-display-name').value=name;app.savePreferences();window.dispatchEvent(new Event('eyes-profile-saved'));refreshIdentity();return true;
 }
 async function submit(event){
  event.preventDefault();if(authBusy||app.working)return;
  const register=mode==='register',password=el('account-password').value;
  if(register&&password!==el('account-confirm').value){el('account-status').textContent='비밀번호 확인이 일치하지 않아요.';return;}
  const body={username:el('account-username').value.trim(),password};
  if(register){body.display_name=el('account-name').value.trim();if(el('account-import-profile').checked)body.preferences=app.preferences();}
  lockAuth(true);el('account-status').textContent=register?'계정을 만들고 있어요…':'로그인하고 있어요…';
  try{clearTimeout(saveTimer);await saveChain.catch(()=>{});const response=await app.api('/api/account/'+mode,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});changeUser(response.user);channel?.postMessage('changed');el('account-dialog').close();}
  catch(error){el('account-status').textContent=error.message;}finally{clearPasswords();lockAuth(false);}
 }
 async function logout(){
  if(authBusy||app.working)return;lockAuth(true);
  try{clearTimeout(saveTimer);await saveChain.catch(()=>{});await app.api('/api/account/logout',{method:'POST'});changeUser(null);channel?.postMessage('changed');el('account-dialog').close();}
  catch(error){el('account-status').textContent=error.message;}finally{lockAuth(false);}
 }
 window.EyesAccount={get user(){return user;},get ready(){return ready;},refreshIdentity,scheduleSave};
 window.addEventListener('eyes-ready',async()=>{
  guestName=readGuestName();el('profile-display-name').value=guestName;refreshIdentity();
  el('profile-register').onclick=saveProfile;
  el('account-open').onclick=()=>{renderDialog();el('account-status').textContent='';el('account-dialog').showModal();};
  el('account-close').onclick=()=>el('account-dialog').close();el('account-dialog').addEventListener('close',clearPasswords);
  el('account-dialog').addEventListener('cancel',event=>{if(authBusy)event.preventDefault();});
  el('account-login-tab').onclick=()=>setMode('login');el('account-register-tab').onclick=()=>setMode('register');el('account-form').onsubmit=submit;el('account-logout').onclick=logout;setMode('login');
  try{const response=await app.api('/api/account/me');if(response.user)changeUser(response.user,false);}catch{status('계정 연결을 확인하지 못했어요. 새로고침해 주세요.');}
  finally{ready=true;window.dispatchEvent(new Event('eyes-session-ready'));}
 });
 if(channel)channel.onmessage=()=>refreshSession();
})();
