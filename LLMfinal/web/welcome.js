(function(){
 'use strict';
 const el=id=>document.getElementById(id);
 let registering=false,working=false,current=null,invalidAnnounced=false,movingFocus=false,chosen=false,lastSpeech='';
 const destination=new URLSearchParams(location.search).get('next')==='/admin'?'/admin':'/shop?resume=1';
 const speech=window.EyesSpeech.createController(window,state=>{
  el('entry-audio-status').textContent=['error','unsupported'].includes(state.state)?state.message:'';
 });
 const automatic=()=>window.EyesAccess.automatic();
 const pointer='버튼을 터치하거나 마우스로 눌러 선택해 주세요.';
 function say(text,manual=false,remember=true){
  if(!text||(!manual&&!automatic()))return;
  if(remember)lastSpeech=text;speech.speak(text);
 }
 function focus(id){
  const target=typeof id==='string'?el(id):id;
  if(!target||target.disabled)return;
  movingFocus=true;try{target.focus();}finally{movingFocus=false;}
 }
 function status(message){el('entry-status').textContent=message;say(message);}
 function currentStep(){return !el('entry-mode').hidden?'mode':!el('entry-auth').hidden?'auth':'choice';}
 function focusedText(){
  const node=document.activeElement;
  return node&&node!==document.body?EyesAccess.control(node):'';
 }
 function choicesText(full=false){
  return '이용 방법 선택 화면이에요. 로그인 없이 이용하면 이번 이용 동안만 확인 항목을 사용하고, 프로필과 사진은 저장하지 않아요. 저장한 프로필을 불러오려면 로그인하고 이용 버튼을 눌러 주세요. '+pointer+' '+EyesAccess.controls(['entry-guest','entry-login',...(full?['entry-mode-change']:[])]);
 }
 function authText(full=false){
  const heading=registering?'회원가입':'로그인';
  const order=registering?'아이디, 이름 또는 별명, 비밀번호, 비밀번호 확인 입력칸을 차례로 눌러 입력해 주세요. 비밀번호는 10자 이상이에요.':'아이디와 비밀번호 입력칸을 눌러 입력해 주세요.';
  return heading+' 화면이에요. '+order+' 입력을 마치면 '+(registering?'회원가입하고 계속':'로그인하고 계속')+' 버튼을 눌러 주세요. 비밀번호의 내용은 읽지 않아요.'+
   (full?' '+EyesAccess.controls(['entry-username',...(registering?['entry-name']:[]),'entry-password',...(registering?['entry-confirm']:[]),'entry-submit','entry-register','entry-back']):'');
 }
 function overview(manual=true){
  if(el('display-settings-dialog')?.open)return say(window.EyesDisplaySettings.describe(),manual,false);
  if(working)return say('처리 중이에요. 잠시 기다려 주세요.',manual);
  const step=currentStep();
  const text=step==='mode'?'안내 방식을 선택하는 첫 화면이에요. 첫 번째는 음성 중심으로 이용, 두 번째는 화면 중심으로 이용 버튼이에요. 음성 중심을 선택하면 화면이 바뀔 때 사용 방법을 읽어드려요. '+pointer:step==='auth'?authText(true):choicesText(true);
  say(text,manual);
 }
 function repeat(){if(el('display-settings-dialog')?.open)overview(true);else if(lastSpeech)say(lastSpeech,true);else overview(true);}
 function stop(){speech.stop();el('entry-audio-status').textContent='음성 안내를 멈췄어요.';}
 function choose(mode){
  speech.stop();EyesAccess.select(mode);chosen=true;
  el('entry-mode').hidden=true;el('entry-choice').hidden=false;el('entry-auth').hidden=true;
  el('entry-mode-change').hidden=false;el('entry-status').textContent='';focus('entry-guest');
  say(choicesText());
 }
 async function api(path,body){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
  try{
   const r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,signal:controller.signal});
   const j=await r.json();if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'입력 내용을 확인해 주세요.');return j;
  }catch(error){if(error.name==='AbortError')throw Error('서버 연결이 늦어지고 있어요. 잠시 후 다시 시도해 주세요.');throw error;}
  finally{clearTimeout(timer);}
 }
 function lock(value){
  working=value;el('entry-form').setAttribute('aria-busy',String(value));
  document.querySelectorAll('button,input').forEach(e=>{if(!['phone-preview-toggle','view-repeat-guide','view-stop-voice'].includes(e.id)&&!e.matches('[data-display-settings-open]')&&!e.closest('.phone-dialog-tools')&&!e.closest('#display-settings-dialog'))e.disabled=value;});
 }
 function clear(){el('entry-password').value='';el('entry-confirm').value='';}
 function clearInvalid(){document.querySelectorAll('#entry-form [aria-invalid]').forEach(node=>node.removeAttribute('aria-invalid'));}
 function inputError(message,target){
  el('entry-status').textContent=message;
  if(target){target.setAttribute('aria-invalid','true');focus(target);}
  say(message+(target?' '+(target.labels?.[0]?.textContent||'입력 항목')+' 입력칸으로 돌아왔어요.':''));
 }
 function auth(register=false){
  registering=register;el('entry-form').dataset.register=String(register);
  el('entry-choice').hidden=true;el('entry-auth').hidden=false;
  el('entry-auth-title').textContent=register?'회원가입':'로그인';
  el('entry-submit').textContent=register?'회원가입하고 계속':'로그인하고 계속';
  el('entry-register').textContent=register?'로그인으로 돌아가기':'회원가입';
  el('entry-name-field').hidden=!register;el('entry-confirm-field').hidden=!register;
  el('entry-name').required=register;el('entry-confirm').required=register;
  el('entry-password').minLength=register?10:1;
  el('entry-password').autocomplete=register?'new-password':'current-password';
  clear();clearInvalid();el('entry-status').textContent='';focus('entry-username');say(authText());
 }
 el('entry-mode-voice').onclick=()=>choose('voice');
 el('entry-mode-screen').onclick=()=>choose('screen');
 el('entry-mode-change').onclick=()=>{
  clear();clearInvalid();speech.stop();el('entry-auth').hidden=true;el('entry-choice').hidden=true;
  el('entry-mode').hidden=false;el('entry-mode-change').hidden=true;focus('entry-mode-voice');overview(false);
 };
 el('entry-guest').onclick=async()=>{
  if(working)return;status('확인할 성분을 설정해 주세요.');lock(true);
  try{await api('/api/account/logout',{});location.assign('/shop?guest=1');}
  catch(error){lock(false);focus('entry-guest');status(error.message+' 로그인 없이 이용 버튼에서 다시 시도할 수 있어요.');}
 };
 el('entry-login').onclick=async()=>{
  if(working)return;lock(true);await sessionReady;
  if(current){status('저장한 프로필을 불러올게요.');location.assign(destination);}
  else{lock(false);auth();}
 };
 el('entry-back').onclick=()=>{
  clear();clearInvalid();el('entry-auth').hidden=true;el('entry-choice').hidden=false;
  el('entry-status').textContent='';focus('entry-guest');say(choicesText());
 };
 el('entry-register').onclick=()=>auth(!registering);
 el('entry-form').addEventListener('input',event=>event.target.removeAttribute('aria-invalid'));
 el('entry-form').addEventListener('invalid',event=>{
  if(invalidAnnounced)return;invalidAnnounced=true;setTimeout(()=>invalidAnnounced=false,0);
  const messages={'entry-username':'아이디는 영문자, 숫자, 밑줄로 3자에서 24자까지 입력해 주세요.','entry-name':'이름 또는 별명을 입력해 주세요.','entry-password':registering?'비밀번호는 10자 이상으로 입력해 주세요.':'비밀번호를 입력해 주세요.','entry-confirm':'비밀번호 확인을 입력해 주세요.'};
  inputError(messages[event.target.id]||'입력 내용을 확인해 주세요.',event.target);
 },true);
 el('entry-form').onsubmit=async event=>{
  event.preventDefault();if(working)return;clearInvalid();
  if(registering&&el('entry-password').value!==el('entry-confirm').value){inputError('두 비밀번호가 달라요. 비밀번호 확인을 다시 입력해 주세요.',el('entry-confirm'));return;}
  const body={username:el('entry-username').value.trim(),password:el('entry-password').value};
  if(registering)body.display_name=el('entry-name').value.trim();
  status(registering?'회원가입을 처리하고 있어요. 잠시만 기다려 주세요.':'로그인하고 있어요. 저장한 프로필을 불러올게요.');lock(true);
  try{await api('/api/account/'+(registering?'register':'login'),body);clear();location.assign(destination);}
  catch(error){
   clear();lock(false);
   inputError(error.message+' 비밀번호는 지워졌어요. 다시 입력한 뒤 계속 버튼을 눌러 주세요.',el('entry-password'));
  }
 };
 const sessionReady=api('/api/account/me').then(r=>{
  current=r.user;el('entry-current').textContent=current?'로그인된 계정이 있어요.':'';
 }).catch(()=>{});
 window.addEventListener('eyes-access-focus',event=>{if(!movingFocus&&chosen)say(event.detail.text,false,false);});
 document.addEventListener('keydown',event=>{
  if(event.defaultPrevented||window.EyesApp||!event.altKey||!event.shiftKey||event.ctrlKey||event.metaKey)return;
  const code=event.code||'';if(!['KeyH','KeyR','KeyS'].includes(code))return;
  event.preventDefault();event.stopPropagation();
  if(code==='KeyH')overview(true);else if(code==='KeyR')repeat();else stop();
 });
 window.EyesWelcome={overview,repeat,stop,announce:text=>say(text,false,false)};
 window.addEventListener('pagehide',()=>{clear();speech.stop();});
})();
