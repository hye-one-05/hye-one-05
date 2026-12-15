(function(root){
 'use strict';
 const aliases={'계란':'달걀','난류':'달걀','소고기':'쇠고기'};
 function koreanNumber(n){
  const digits=['','일','이','삼','사','오','육','칠','팔','구'];
  if(n===0)return '영';if(n===100)return '백';
  return (n>=10?(n>=20?digits[Math.floor(n/10)]:'')+'십':'')+digits[n%10];
 }
 function parse(field,raw,current,supported){
  let text=String(raw||'').normalize('NFKC').trim().replace(/[.!?。]+$/,'').trim();
  if(!text)throw Error('인식한 내용이 없어요. 다시 말하거나 직접 입력해 주세요.');
  if(/없|아니|않|빼|제외|괜찮|해제|취소|삭제|말고/.test(text))throw Error('추가할 항목만 말해 주세요. 제외·부정 표현은 자동 적용하지 않아요.');
  if(field==='allergens'){
   text=text.replace(/^알[레러]르기(?:는|가|항목은|항목에)?\s*/,'').replace(/(?:에\s*)?알[레러]르기(?:가)?\s*(?:있어요|있습니다|있어|등록)?$/,'').trim();
   const names=[...supported,...Object.keys(aliases)].sort((a,b)=>b.length-a.length);const found=[];
   while(text){
    const name=names.find(x=>text.startsWith(x));
    if(!name)throw Error('지원하는 항목 이름만 말해 주세요. 예: 우유와 땅콩. 인식한 내용은 직접 고칠 수 있어요.');
    found.push(aliases[name]||name);text=text.slice(name.length);
    if(!text)break;
    const separator=text.match(/^(?:[\s,，·、]+|그리고\s*|이랑\s*|하고\s*|랑\s*|와\s*|과\s*)+/);
    if(!separator)throw Error('항목 사이를 띄우거나 ‘그리고’로 구분해 주세요.');
    text=text.slice(separator[0].length);
   }
   const value=[...new Set([...current.allergens,...found])];
   if(value.length>10)throw Error('알레르기 확인 항목은 10개까지예요. 기존 목록을 먼저 수정해 주세요.');
   return {field,value,summary:'적용할 알레르기 목록은 '+value.join(', ')+'입니다. 기존 항목을 지우지 않고 추가합니다.'};
  }
  if(field==='avoid'){
   text=text.replace(/^기피\s*성분(?:은|으로)?\s*/,'').trim();
   if(!/^[가-힣a-zA-Z0-9 -]{1,30}$/.test(text)||/[요다]$/.test(text))throw Error('기피 성분은 한 번에 이름 하나만 말해 주세요. 예: 카페인.');
   const value=[...new Set([...current.avoid_ingredients,text])];
   if(value.length>5||value.join(', ').length>40)throw Error('기피 성분은 5개, 전체 40자까지예요. 기존 목록을 먼저 수정해 주세요.');
   return {field,value,summary:'적용할 기피 성분은 '+value.join(', ')+'입니다. 기존 항목을 지우지 않고 추가합니다.'};
  }
  if(field==='sugar'){
   text=text.replace(/^(?:100\s*(?:g|그램)\s*당\s*)?(?:당류\s*)?(?:기준(?:은)?\s*)?/i,'').replace(/\s*(?:g|그램)\s*(?:이하|까지)?$/i,'').trim();
   let number=Number.NaN;
   if(/^\d+(?:\.\d+)?$/.test(text))number=Number(text);
   else for(let n=0;n<=100;n++)if(text===koreanNumber(n)||(n===0&&text==='공'))number=n;
   if(!Number.isFinite(number)||number<0||number>100)throw Error('당류 기준은 0부터 100그램 사이로 말해 주세요. 예: 십 그램 또는 10그램.');
   return {field,value:number,summary:'100그램당 당류 확인 기준을 '+number+'그램으로 설정합니다. 알레르기와 기피 성분은 유지합니다.'};
  }
  throw Error('입력할 항목을 선택해 주세요.');
 }
 if(typeof module!=='undefined'&&module.exports)module.exports={parse};
 if(typeof document==='undefined')return;
 const $=id=>document.getElementById(id),dialog=$('voice-profile-dialog');
 let recognition=null,epoch=0,pending=null,pendingBase=null,transcriptAtPreview='',listening=false,timeout=null;
 function invalidate(){pending=null;$('voice-profile-apply').disabled=true;$('voice-profile-listen').disabled=true;$('voice-profile-preview').textContent='';}
 function finish(){const wasListening=listening;listening=false;clearTimeout(timeout);$('voice-profile-start').disabled=false;$('voice-profile-stop').disabled=true;if(wasListening)root.dispatchEvent(new Event('eyes-microphone-ended'));}
 function cancel(){epoch++;const old=recognition;recognition=null;if(old){try{old.abort();}catch{}}finish();}
 root.EyesProfileVoice={get listening(){return listening;},cancel};
 function preview(){
  invalidate();
  try{
   pendingBase=JSON.stringify(root.profile());
   pending=parse($('voice-profile-field').value,$('voice-profile-transcript').value,root.profile(),[...document.querySelectorAll('#allergen-options input')].map(x=>x.value));
   transcriptAtPreview=$('voice-profile-transcript').value;
   $('voice-profile-preview').textContent=pending.summary;
   $('voice-profile-status').textContent='내용이 맞으면 확인하고 적용을 눌러 주세요.';
   $('voice-profile-apply').disabled=false;$('voice-profile-listen').disabled=false;
  }
  catch(error){$('voice-profile-status').textContent=error.message;}
 }
 function start(){
  cancel();invalidate();root.stopSpeaking();
  const Constructor=root.SpeechRecognition||root.webkitSpeechRecognition;
  if(!Constructor){$('voice-profile-status').textContent='이 브라우저는 음성 입력을 지원하지 않아요. 기기 키보드의 마이크를 쓰거나 직접 입력해 주세요.';return;}
  const token=epoch;let received=false;
  try{recognition=new Constructor();}catch{$('voice-profile-status').textContent='이 환경에서 음성 입력을 시작하지 못했어요. 직접 입력해 주세요.';return;}
  recognition.lang='ko-KR';recognition.continuous=false;recognition.interimResults=true;recognition.maxAlternatives=1;
  recognition.onresult=event=>{if(token!==epoch||!dialog.open)return;let final='';for(let i=0;i<event.results.length;i++)if(event.results[i].isFinal)final+=event.results[i][0].transcript;if(final){received=true;cancel();$('voice-profile-transcript').value=final;preview();if(pending)$('voice-profile-status').textContent='마이크를 껐어요. 인식한 내용을 확인해 주세요.';}};
  recognition.onerror=event=>{if(token!==epoch)return;const messages={'not-allowed':'마이크 사용이 허용되지 않았어요. 브라우저 권한과 접속 환경을 확인하거나 직접 입력해 주세요.','audio-capture':'마이크를 사용할 수 없어요. 기기의 마이크 설정을 확인해 주세요.','no-speech':'말소리를 듣지 못했어요. 다시 시작해 주세요.','network':'음성 인식 서비스에 연결하지 못했어요. 네트워크를 확인하거나 직접 입력해 주세요.','service-not-allowed':'현재 브라우저 환경에서 음성 인식을 사용할 수 없어요. 직접 입력해 주세요.'};const message=messages[event.error]||'음성을 인식하지 못했어요. 다시 시도하거나 직접 입력해 주세요.';cancel();$('voice-profile-status').textContent=message;};
  recognition.onend=()=>{if(token!==epoch)return;finish();if(!received&&$('voice-profile-status').textContent==='듣고 있어요. 항목을 말해 주세요.')$('voice-profile-status').textContent='인식한 내용이 없어요. 다시 시작하거나 직접 입력해 주세요.';};
  $('voice-profile-transcript').value='';$('voice-profile-status').textContent='듣고 있어요. 항목을 말해 주세요.';listening=true;$('voice-profile-start').disabled=true;$('voice-profile-stop').disabled=false;
  root.dispatchEvent(new Event('eyes-microphone-started'));
  try{recognition.start();timeout=setTimeout(()=>{if(token!==epoch)return;cancel();$('voice-profile-status').textContent='음성 입력 시간이 끝났어요. 필요하면 다시 시작해 주세요.';},20000);}catch{cancel();$('voice-profile-status').textContent='음성 입력을 시작하지 못했어요. 브라우저 권한을 확인하거나 직접 입력해 주세요.';}
 }
 $('voice-profile-open').onclick=()=>{cancel();invalidate();dialog.showModal();$('voice-profile-status').textContent='말하기 시작을 누르면 마이크 권한을 요청해요.';$('voice-profile-field').focus();};
 $('voice-profile-start').onclick=start;
 $('voice-profile-stop').onclick=()=>{if(recognition){recognition.stop();$('voice-profile-status').textContent='말하기를 중지했어요. 인식한 내용을 확인해 주세요.';}};
 $('voice-profile-check').onclick=()=>{cancel();preview();};
 $('voice-profile-listen').onclick=()=>{if(pending){cancel();root.speakText(pending.summary+' 맞게 인식됐다면 확인하고 적용을 눌러 주세요.');}};
 $('voice-profile-transcript').addEventListener('input',()=>{if(listening)cancel();invalidate();});
 $('voice-profile-field').onchange=()=>{cancel();invalidate();$('voice-profile-transcript').value='';$('voice-profile-example').textContent={allergens:'예: 우유와 땅콩. 추가할 항목 이름만 말해 주세요.',avoid:'예: 카페인. 추가할 기피 성분 이름 하나만 말해 주세요.',sugar:'예: 십 그램. 100그램당 기준값을 말해 주세요.'}[$('voice-profile-field').value];$('voice-profile-status').textContent='새 항목을 선택했어요. 말하기 시작을 눌러 주세요.';};
 $('voice-profile-apply').onclick=()=>{if(!pending||pending.field!==$('voice-profile-field').value||transcriptAtPreview!==$('voice-profile-transcript').value)return;if(pendingBase!==JSON.stringify(root.profile())){invalidate();$('voice-profile-status').textContent='프로필이 변경됐어요. 변경 내용 확인을 다시 눌러 주세요.';return;}cancel();if(pending.field==='allergens')document.querySelectorAll('#allergen-options input').forEach(x=>x.checked=pending.value.includes(x.value));else if(pending.field==='avoid')$('avoid').value=pending.value.join(', ');else{$('sugar-enabled').checked=true;$('sugar-limit').value=pending.value;}$('profile-save-status').textContent='음성으로 확인한 항목을 적용했어요.';root.changedProfile();dialog.close();};
 $('voice-profile-close').onclick=()=>{cancel();dialog.close();};
 dialog.addEventListener('close',()=>{cancel();invalidate();root.stopSpeaking();$('voice-profile-open').focus();});
 dialog.addEventListener('cancel',cancel);
 root.addEventListener('eyes-account-changing',()=>{cancel();invalidate();if(dialog.open)dialog.close();$('voice-profile-transcript').value='';});
 root.addEventListener('beforeunload',cancel);
 root.addEventListener('pagehide',cancel);
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&listening){cancel();$('voice-profile-status').textContent='화면을 벗어나 마이크를 껐어요. 다시 입력하려면 말하기 시작을 눌러 주세요.';}});
})(typeof globalThis==='undefined'?this:globalThis);
