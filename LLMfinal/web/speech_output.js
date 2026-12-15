/* Browser speech lifecycle. No model, microphone, or paid speech API. */
(function(root){
 'use strict';
 function normalizeText(text){return text.replace(/(\d+(?:\.\d+)?)\s*m[lL](?=$|[^A-Za-z])/g,'$1 밀리리터').replace(/(\d+(?:\.\d+)?)\s*(kg|mg|g)(?=$|[^A-Za-z])/g,(_,value,unit)=>value+' '+({kg:'킬로그램',mg:'밀리그램',g:'그램'}[unit])).replace(/(\d+(?:\.\d+)?)\s*%/g,'$1 퍼센트').replace(/상품\s*DB/g,'상품 정보').replace(/\bDB\b/g,'상품 데이터베이스');}
 function createController(env,report=()=>{},options={}){
  let current=null,sequence=0;
  const synth=env.speechSynthesis,waitMs=options.voiceWaitMs??800,startMs=options.startTimeoutMs??8000;
  const supported=()=>Boolean(synth&&typeof synth.speak==='function'&&typeof env.SpeechSynthesisUtterance==='function');
  const korean=v=>/^ko(?:[-_]|$)/i.test(v.lang||'');
  function voices(){try{return {items:Array.from(synth?.getVoices?.()||[]),failed:false};}catch{return {items:[],failed:true};}}
  function choose(items){return items.filter(korean).sort((a,b)=>Number(b.localService===true)-Number(a.localService===true)||Number(b.default===true)-Number(a.default===true))[0]||null;}
  function inspect(){
   if(!supported())return {state:'unsupported',message:'이 브라우저는 음성 안내를 지원하지 않아요. 화면의 설명을 확인해 주세요.'};
   const list=voices();if(list.failed)return {state:'unavailable',message:'기기의 음성 목록을 읽지 못했어요. 브라우저를 다시 열거나 소리 설정을 확인해 주세요.'};
   const voice=choose(list.items);
   return voice?{state:'ready',message:'한국어 음성을 사용할 수 있어요. 시험 듣기로 실제 소리를 확인해 주세요.',voiceName:voice.name,local:voice.localService===true}:
       {state:'missing_korean',message:'한국어 음성이 아직 목록에 없어요. 시험 듣기를 눌러 보고, 들리지 않으면 기기의 한국어 음성 설정을 확인해 주세요.'};
  }
  function clear(request){if(!request)return;env.clearTimeout(request.waitTimer);env.clearTimeout(request.startTimer);}
  function stop(){
   sequence++;clear(current);current=null;
   try{synth?.cancel?.();return true;}catch{try{synth?.pause?.();}catch{}return false;}
  }
  function fail(request,message){
   if(current!==request)return;
   stop();report({state:'error',message});
  }
  function start(request){
   if(current!==request||request.sequence!==sequence)return;
   env.clearTimeout(request.waitTimer);const list=voices();
   if(list.failed){fail(request,inspect().message);return;}
   let utterance;
   try{utterance=new env.SpeechSynthesisUtterance(request.text);}catch{fail(request,'음성 안내를 준비하지 못했어요. 기기의 한국어 음성과 소리 설정을 확인해 주세요.');return;}
   const voice=choose(list.items);
   try{utterance.lang='ko-KR';utterance.rate=1.15;if(voice)utterance.voice=voice;}catch{fail(request,'한국어 음성을 설정하지 못했어요. 기기의 한국어 음성과 소리 설정을 확인해 주세요.');return;}
   request.utterance=utterance;
   utterance.onstart=()=>{if(current===request){env.clearTimeout(request.startTimer);report({state:'speaking',message:'음성 안내를 재생하고 있어요.'});}};
   utterance.onend=()=>{if(current===request){clear(request);current=null;report({state:'ended',message:'음성 안내를 마쳤어요.'});}};
   utterance.onerror=event=>{
    if(current!==request)return;
    if(['canceled','interrupted'].includes(event.error)){clear(request);current=null;report({state:'stopped',message:'음성 안내가 중지됐어요. 다시 들으려면 듣기 버튼을 눌러 주세요.'});return;}
    const messages={
     'not-allowed':'브라우저가 음성 재생을 제한했어요. 안내 듣기 또는 음성 시험 듣기를 직접 눌러 주세요.',
     'language-unavailable':'한국어 음성을 사용할 수 없어요. 기기의 한국어 음성 설정을 확인해 주세요.',
     'voice-unavailable':'선택한 음성을 사용할 수 없어요. 기기의 한국어 음성 설정을 확인해 주세요.',
     'audio-busy':'소리 출력 장치가 사용 중이에요. 다른 앱의 소리 사용을 확인하고 다시 눌러 주세요.',
     'audio-hardware':'소리 출력 장치를 사용할 수 없어요. 스피커나 이어폰 연결을 확인해 주세요.',
     'network':'기기의 음성 서비스에 연결하지 못했어요. 연결 상태를 확인하거나 기기에 설치한 한국어 음성을 사용해 주세요.'};
    fail(request,messages[event.error]||'음성을 재생하지 못했어요. 기기의 한국어 음성과 소리 설정을 확인해 주세요.');
   };
   request.startTimer=env.setTimeout(()=>fail(request,'음성 재생 시작을 확인하지 못했어요. 볼륨과 브라우저 음소거를 확인한 뒤 듣기 버튼을 다시 눌러 주세요.'),startMs);
   report({state:'queued',message:voice?'한국어 음성 재생을 요청했어요.':'한국어 음성이 목록에 없어 기기의 기본 음성으로 재생을 시도합니다.'});
   try{if(synth.paused)synth.resume();synth.speak(utterance);}catch{fail(request,'음성 재생을 시작하지 못했어요. 기기의 한국어 음성과 소리 설정을 확인해 주세요.');}
  }
  function speak(text){
   if(typeof text!=='string'||!text.trim())return false;
   if(!stop()){report({state:'error',message:'이전 음성을 중지하지 못했어요. 브라우저의 소리를 끈 뒤 다시 열어 주세요.'});return false;}
   if(!supported()){report({state:'unsupported',message:inspect().message});return false;}
   const list=voices();if(list.failed){report({state:'error',message:inspect().message});return false;}
   const request={text:normalizeText(text),sequence};current=request;
   if(choose(list.items))start(request);
   else{report({state:'waiting',message:'기기의 한국어 음성을 준비하고 있어요.'});request.waitTimer=env.setTimeout(()=>start(request),waitMs);}
   return true;
  }
  function changed(){
   options.onVoicesChanged?.();
   if(current&&!current.utterance&&choose(voices().items))start(current);
  }
  try{synth?.addEventListener?.('voiceschanged',changed);}catch{}
  return {speak,stop,inspect,dispose(){stop();try{synth?.removeEventListener?.('voiceschanged',changed);}catch{}}};
 }
 if(typeof module==='object'&&module.exports)module.exports={createController,normalizeText};else root.EyesSpeech={createController,normalizeText};
})(typeof window==='undefined'?globalThis:window);
