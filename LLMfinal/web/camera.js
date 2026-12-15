(function(){
 'use strict';
 const el=id=>document.getElementById(id),app=window.EyesApp;
 let stream=null,version=0,interval=null,previous=null,stable=0,additional=false,epoch=0,capturing=false,auto=false,autoRequested=false,identityRetake=false;
 let controller=null,lastCheck=0,checked=null,scene=0,guideSpoke=false,lastSpoken='',lastSpokenAt=0,pendingCode='',pendingCount=0,introductoryGuide=false,introRequestId=null,returnTarget=null,pendingDisplayHint=null;
 function hint(code,message,force=false){
  const key=code==='text_edge'?code+':'+message:code;
  const visibleMessage=code==='start'?(auto?'상품을 고정하면 자동으로 촬영합니다.':'촬영 버튼을 누르거나 자동 확인을 선택하세요.'):message;
  if(el('camera-status').textContent!==visibleMessage)el('camera-status').textContent=visibleMessage;
  if(el('display-settings-dialog')?.open){pendingDisplayHint={code,message,force};return;}
  if(pendingCode===key)pendingCount++;else{pendingCode=key;pendingCount=1;}
  if(!force&&(pendingCount<2||lastSpoken===key||Date.now()-lastSpokenAt<9000))return;
  if(window.EyesAccess&&!EyesAccess.automatic()&&code!=='repeat')return;
  if(!force&&['speaking','queued'].includes(app.voiceState))return;
  if(!force&&!el('camera-guide-voice').checked)return;
  lastSpoken=key;lastSpokenAt=Date.now();guideSpoke=true;
  const notice=['start','camera_error','unsupported'].includes(code)?(window.EyesAssisted?.takeProfileNotice()||''):'';
  app.speakText(notice+message+(['start','repeat','camera_error','unsupported','disconnected'].includes(code)?' '+(window.EyesAccess?.cameraControls(code==='repeat')||''):''),{purpose:['start','repeat'].includes(code)?'camera-intro':'camera-hint'});
 }
 function frameMessage(result,video){
  if(result.code!=='text_edge'||result.coordinate_space!=='unmirrored_camera_pixels'||!Array.isArray(result.clipped_edges))return result.message;
  let edges=result.clipped_edges.filter(x=>['left','right','top','bottom'].includes(x));
  // Canvas uploads contain raw pixels. Flip only the preview-relative wording
  // if CSS explicitly mirrors that preview; never guess a person's left/right.
  try{const transform=getComputedStyle(video).transform,matrix=new DOMMatrixReadOnly(transform==='none'?undefined:transform);if(matrix.a<0&&matrix.a*matrix.d-matrix.b*matrix.c<0)edges=edges.map(x=>x==='left'?'right':x==='right'?'left':x);}catch{}
  if(!edges.length)return result.message;
  if(edges.includes('left')&&edges.includes('right')||edges.includes('top')&&edges.includes('bottom'))return '글자가 화면 양쪽 가장자리에 걸려 있어요. 상품을 카메라에서 조금 멀리 떼어 전체가 들어오게 해 주세요.';
  const names={left:'왼쪽',right:'오른쪽',top:'위쪽',bottom:'아래쪽'},moves={left:'오른쪽',right:'왼쪽',top:'아래쪽',bottom:'위쪽'};
  return '화면 '+edges.map(x=>names[x]).join('과 ')+'의 글자가 걸려 있어요. 카메라는 고정하고 상품이 화면 '+edges.map(x=>moves[x]).join('과 ')+'으로 조금 이동하도록 맞춰 주세요.';
 }
 function stopAuto(){auto=false;el('camera-auto').setAttribute('aria-pressed','false');el('camera-auto').textContent='고정하면 자동 확인';}
 function release(){
  version++;clearInterval(interval);interval=null;controller?.abort();controller=null;stopAuto();previous=null;stable=0;checked=null;scene++;introductoryGuide=false;introRequestId=null;pendingDisplayHint=null;
  if(guideSpoke){app.stopSpeaking();guideSpoke=false;}
  if(stream)stream.getTracks().forEach(track=>track.stop());stream=null;el('camera-video').srcObject=null;el('camera-capture').disabled=true;el('camera-auto').disabled=true;
 }
 function deviceControls(retry=false){
  el('camera-retry').hidden=!retry;el('camera-retry').disabled=false;
  el('camera-device-controls').hidden=el('camera-device-choice').hidden&&!retry;
  el('camera-dialog').classList.toggle('camera-has-devices',!el('camera-device-controls').hidden);
 }
 async function refreshDevices(current,media){
  if(!navigator.mediaDevices?.enumerateDevices)return;
  try{
   const devices=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput'&&d.deviceId);
   if(current!==version||!el('camera-dialog').open||media!==stream)return;
   const select=el('camera-device'),active=media?.getVideoTracks()[0]?.getSettings?.().deviceId||select.value;
   select.replaceChildren();
   for(const [i,device] of devices.entries()){const option=document.createElement('option');option.value=device.deviceId;option.textContent=device.label||`카메라 ${i+1}`;select.append(option);}
   if(devices.some(d=>d.deviceId===active))select.value=active;
   el('camera-device-choice').hidden=devices.length<2;select.disabled=!media||capturing;
   deviceControls(!media&& !el('camera-retry').hidden);
  }catch{/* An unavailable device list must not interrupt a working preview. */}
 }
 function cameraEnded(current){
  if(current!==version||!el('camera-dialog').open)return;
  release();capturing=false;deviceControls(true);el('camera-device').disabled=false;
  hint('disconnected','카메라 연결이 끊겼어요. 연결과 권한을 확인한 뒤 카메라 다시 연결을 눌러 주세요. 다른 카메라나 사진 선택도 이용할 수 있어요.',el('camera-guide-voice').checked);
 }
 async function startCamera(deviceId=''){
  release();capturing=false;lastCheck=0;lastSpoken='';lastSpokenAt=0;pendingCode='';pendingCount=0;
  const current=version;el('camera-device').disabled=true;el('camera-retry').disabled=true;el('camera-status').textContent='카메라 연결과 권한을 확인하고 있어요.';
  if(window.EyesAccess?.automatic()){guideSpoke=true;app.speakText('카메라를 연결하고 있어요. 권한을 물으면 허용을 눌러 주세요.',{purpose:'camera-permission'});}
  let permissionTimer=null,expired=false;
  try{
   const video={width:{ideal:1280},height:{ideal:720},...(deviceId?{deviceId:{exact:deviceId}}:{facingMode:{ideal:'environment'}})};
   const connection=navigator.mediaDevices.getUserMedia({video,audio:false}).then(media=>{
    // Permission prompts cannot be aborted; release a stream allowed after timeout.
    if(expired)media.getTracks().forEach(track=>track.stop());
    return media;
   });
   const media=await Promise.race([connection,new Promise((_,reject)=>{permissionTimer=setTimeout(()=>{expired=true;reject(new DOMException('Camera permission timed out','TimeoutError'));},15000);})]);
   clearTimeout(permissionTimer);
   if(current!==version||!el('camera-dialog').open){media.getTracks().forEach(track=>track.stop());return;}
   stream=media;const tracks=media.getVideoTracks();
   if(!tracks.length||tracks.some(t=>t.readyState==='ended'))throw new Error('ended');
   tracks.forEach(track=>track.addEventListener('ended',()=>cameraEnded(current),{once:true}));
   el('camera-video').srcObject=media;await el('camera-video').play();if(current!==version)return;
   el('camera-capture').disabled=false;el('camera-auto').disabled=false;deviceControls(false);el('camera-device').disabled=false;
   if(autoRequested){auto=true;el('camera-auto').setAttribute('aria-pressed','true');el('camera-auto').textContent='자동 확인 중지';}
   introductoryGuide=window.EyesAccess?.automatic()===true;
   hint('start',el('camera-description').textContent+(auto?' 글자가 읽히고 화면이 안정되면 한 번 자동 촬영합니다.':''),el('camera-guide-voice').checked);startGuidance();
   await refreshDevices(current,media);
  }catch(error){
   if(current!==version)return;release();deviceControls(true);el('camera-device').disabled=false;
   hint('camera_error',error.name==='TimeoutError'?'카메라 권한 응답이 늦어지고 있어요. 권한을 확인한 뒤 카메라 다시 연결을 누르거나 사진 선택을 이용해 주세요.':error.name==='NotAllowedError'?'카메라 권한이 꺼져 있어요. 주소창의 카메라 권한을 허용한 뒤 다시 연결하거나 사진 선택을 이용해 주세요.':['NotFoundError','OverconstrainedError'].includes(error.name)?'선택한 카메라를 찾지 못했어요. 다른 카메라를 선택하거나 기기 촬영 · 사진 선택을 이용해 주세요.':'카메라를 열지 못했어요. 다른 앱의 카메라 사용과 연결 상태를 확인한 뒤 다시 연결해 주세요.',el('camera-guide-voice').checked);
  }
  finally{clearTimeout(permissionTimer);}
 }
 function close(){release();if(el('camera-dialog').open)el('camera-dialog').close();}
 async function open(options={}){
  if(app.working)return;const opener=document.activeElement;close();returnTarget=opener;additional=Boolean(options.additional);autoRequested=Boolean(options.auto??window.EyesAssisted?.active);epoch=app.epoch;
  el('camera-device').replaceChildren();el('camera-device-choice').hidden=true;deviceControls(false);
  el('camera-title').textContent=additional?'같은 상품의 표시 추가 확인':'카메라로 상품 확인';el('camera-voice-status').hidden=true;el('camera-voice-status').textContent='';
  identityRetake=additional&&Boolean(app.latest?.front_candidates?.length||['recognition_failed','identity_incomplete','identity_conflict'].includes(app.latest?.identification_status));
  el('camera-description').textContent=identityRetake?'상품 앞면의 제품명·맛·용량을 가까이 보여 주세요.':additional?(app.latest?.next_capture_instruction||'같은 상품의 원재료·알레르기 표시를 보여 주세요.'):'상품 앞면의 제품명·맛·용량을 렌즈 쪽으로 보여 주세요.';
  el('camera-auto-voice').checked=el('auto-voice').checked;el('camera-status').textContent='카메라 권한을 확인하고 있어요.';el('camera-dialog').showModal();
  if(!navigator.mediaDevices?.getUserMedia){hint('unsupported','이 주소 또는 브라우저에서는 카메라 미리보기를 지원하지 않아요. 아래 기기 촬영 · 사진 선택을 이용해 주세요.',el('camera-guide-voice').checked);return;}
  await startCamera();
 }
 function startGuidance(){
  const canvas=document.createElement('canvas');canvas.width=192;canvas.height=144;const ctx=canvas.getContext('2d',{willReadFrequently:true});
  interval=setInterval(()=>{
   const video=el('camera-video');if(!stream||capturing||!video.videoWidth||el('display-settings-dialog')?.open)return;
   ctx.drawImage(video,0,0,192,144);const quality=window.EyesCameraQuality.measure(ctx.getImageData(0,0,192,144).data,192,144,previous);previous=quality.gray;
   stable=quality.ready?stable+1:0;
   if(!quality.ready){scene++;checked=null;hint(quality.code,quality.message);return;}
   if(checked&&Date.now()-checked.at<15000){hint(checked.code,checked.message);if(auto&&stable>=4&&checked.ready&&!introductoryGuide&&!['speaking','queued','waiting'].includes(app.voiceState))capture();}
   else hint('steady','상품의 글자 면을 가운데 비추고 잠시 고정해 주세요. 글자를 확인하고 있어요.');
   if(!capturing&&stable>=3&&!controller&&Date.now()-lastCheck>=8000)checkText(video);
  },700);
 }
 async function checkText(video){
  const current=version,currentScene=scene;lastCheck=Date.now();const canvas=document.createElement('canvas'),scale=Math.min(1,960/Math.max(video.videoWidth,video.videoHeight));canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
  const request=new AbortController();controller=request;const timeout=setTimeout(()=>request.abort(),30000);
  try{
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.8));
   if(!blob||current!==version||request.signal.aborted)return;
   const form=new FormData();form.append('image',blob,'frame.jpg');form.append('additional',String(additional&&!identityRetake));
   const response=await fetch('/api/camera-check',{method:'POST',body:form,signal:request.signal});if(!response.ok)throw new Error('frame');const result=await response.json();
   if(current!==version||currentScene!==scene||capturing)return;
   if(['busy','waiting'].includes(result.code))return;
   checked={...result,message:frameMessage(result,video),at:Date.now()};if(!el('display-settings-dialog')?.open)hint(checked.code,checked.message);
  }catch(error){if(current===version&&el('camera-dialog').open&&!capturing){checked={code:'unavailable',ready:false,at:Date.now(),message:'자동 글자 확인이 지연되고 있어요. 상품을 고정하고 촬영하고 확인 버튼을 눌러 주세요. 직접 촬영은 계속 이용할 수 있어요.'};if(!el('display-settings-dialog')?.open)hint(checked.code,checked.message,el('camera-guide-voice').checked);}}
  finally{clearTimeout(timeout);if(controller===request)controller=null;}
 }
 async function capture(){
  if(capturing||!stream||epoch!==app.epoch||app.working)return;
  const video=el('camera-video');if(!video.videoWidth||!video.videoHeight){hint('preparing','화면을 준비하고 있어요. 잠시 뒤 다시 촬영해 주세요.');return;}
  capturing=true;const current=version,useAdditional=additional;clearInterval(interval);interval=null;controller?.abort();stopAuto();el('camera-capture').disabled=true;el('camera-auto').disabled=true;el('camera-device').disabled=true;
  const canvas=document.createElement('canvas'),scale=Math.min(1,1600/Math.max(video.videoWidth,video.videoHeight));canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
  canvas.toBlob(blob=>{
   if(current!==version||epoch!==app.epoch)return;
   if(!blob){capturing=false;el('camera-capture').disabled=false;el('camera-auto').disabled=false;el('camera-device').disabled=false;hint('blob_error','사진을 만들지 못했어요. 다시 촬영해 주세요.');startGuidance();return;}
   close();app.analyzeFile(new File([blob],'eyes-camera.jpg',{type:'image/jpeg',lastModified:Date.now()}),useAdditional);
  },'image/jpeg',.92);
 }
 function toggleAuto(){
  if(auto){autoRequested=false;stopAuto();hint('manual','자동 확인을 중지했어요. 직접 촬영할 수 있어요.',el('camera-guide-voice').checked);return;}
  autoRequested=true;auto=true;el('camera-auto').setAttribute('aria-pressed','true');el('camera-auto').textContent='자동 확인 중지';hint('auto','상품을 가운데 두고 고정해 주세요. 글자 일부가 읽히고 화면이 안정되면 한 번 촬영합니다.',el('camera-guide-voice').checked);
 }
 window.EyesCamera={open,close};
 window.addEventListener('eyes-display-settings-closed',()=>{const pending=pendingDisplayHint;pendingDisplayHint=null;if(pending&&el('camera-dialog').open)hint(pending.code,pending.message,pending.force);});
 window.addEventListener('eyes-speech-requested',event=>{if(el('camera-dialog').open&&event.detail.purpose==='camera-intro'){introductoryGuide=true;introRequestId=event.detail.requestId;}});
 window.addEventListener('eyes-speech-state',event=>{
  if(!introductoryGuide||event.detail.requestId!==introRequestId)return;
  if(event.detail.state==='ended'){introductoryGuide=false;introRequestId=null;}
  else if(['error','unsupported','stopped'].includes(event.detail.state)){introductoryGuide=false;introRequestId=null;autoRequested=false;stopAuto();el('camera-status').textContent='음성 안내가 멈춰 자동 촬영도 잠시 껐어요. 촬영하고 확인을 누르거나, 촬영 안내를 다시 들은 뒤 자동 확인을 켜 주세요.';}
 });
 window.addEventListener('eyes-ready',()=>{
  el('camera-close').onclick=close;el('camera-dialog').addEventListener('close',()=>{if(!el('camera-dialog').open){release();if(!app.working&&!document.querySelector('dialog[open]')){const target=returnTarget?.getClientRects().length&&!returnTarget.disabled?returnTarget:app.latest?el('result'):el('start-shopping');target?.focus({preventScroll:true});}}});el('camera-dialog').addEventListener('cancel',release);
  el('camera-device').onchange=()=>{autoRequested=false;startCamera(el('camera-device').value);};
  el('camera-retry').onclick=()=>startCamera(el('camera-device').value);
  el('camera-capture').onclick=capture;el('camera-auto').onclick=toggleAuto;
  el('additional-camera').onclick=()=>open({additional:true});
  el('camera-fallback').onclick=()=>{const input=additional?'additional-input':'camera-input';close();el(input).click();};
  el('camera-repeat-guide').onclick=()=>hint('repeat',el('camera-description').textContent+' '+el('camera-status').textContent,true);
  el('camera-guide-voice').onchange=()=>{if(!el('camera-guide-voice').checked){app.stopSpeaking();guideSpoke=false;}else hint('enabled',el('camera-status').textContent,true);};
  el('camera-auto-voice').onchange=()=>{el('auto-voice').checked=el('camera-auto-voice').checked;el('profile-auto-voice').checked=el('auto-voice').checked;app.savePreferences();};
 });
 navigator.mediaDevices?.addEventListener?.('devicechange',()=>{if(el('camera-dialog').open&&stream)refreshDevices(version,stream);});
 window.addEventListener('pagehide',close);window.addEventListener('eyes-account-changing',close);document.addEventListener('visibilitychange',()=>{if(document.hidden)close();});
})();
