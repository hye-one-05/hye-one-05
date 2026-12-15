(function(root,factory){const value=factory();if(typeof module==='object'&&module.exports)module.exports=value;else root.EyesAnalysisRequests=value;})(typeof window==='object'?window:globalThis,function(){
 'use strict';
 function create({api,onProgress=()=>{},delay=800,interval=1500,schedule=setTimeout,cancel=clearTimeout}){
  let active=null;
  function waiting(){return Object.assign(new Error('분석 응답을 받지 못했어요. 새로 분석하지 않고 기존 요청의 진행 상태를 다시 확인할 수 있어요.'),{recoverable:true});}
  function failed(status){return Object.assign(new Error(status.error||'분석을 완료하지 못했습니다.'),{status:status.status_code||500});}
  function halt(record){if(record){cancel(record.timer);record.stopped=true;}}
  function stop(){halt(active);active=null;}
  async function status(record){return api('/api/analysis-progress/'+record.id,{},6000);}
  async function poll(record){
   if(record!==active||record.stopped)return;
   try{const state=await status(record);if(record!==active||record.stopped)return;onProgress(state);if(state.state==='complete')record.resolve(state.result);else if(state.state==='failed')record.reject(failed(state));}
   catch{/* Connection loss must not start a replacement analysis. */}
   if(record===active&&!record.stopped)record.timer=schedule(()=>poll(record),interval);
  }
  async function recoverRecord(record){
   const state=await status(record);
   if(record!==active)throw Object.assign(new Error('새 요청으로 바뀌었습니다.'),{stale:true});
   if(state.state==='complete'){stop();return state.result;}
   if(state.state==='failed'){stop();throw failed(state);}
   throw waiting();
  }
  async function submit(id,path,options){
   stop();const record={id,stopped:false,timer:null};record.completion=new Promise((resolve,reject)=>{record.resolve=resolve;record.reject=reject;});active=record;record.timer=schedule(()=>poll(record),delay);
   try{const result=await Promise.race([api(path,options),record.completion]);if(active===record)stop();return result;}
   catch(error){
    if(active!==record)throw Object.assign(error,{stale:true});
    halt(record);
    if(error.status&&error.status!==409){active=null;throw error;}
    try{return await recoverRecord(record);}
    catch(recovery){
     if(recovery.stale||recovery.recoverable||recovery.status&&recovery.status!==404)throw recovery;
     throw waiting();
    }
   }
  }
  async function recover(){
   if(!active)throw new Error('다시 확인할 분석 요청이 없습니다.');
   const record=active;
   try{return await recoverRecord(record);}
   catch(error){
    if(error.status===404){active=null;throw Object.assign(new Error('이전 요청을 찾지 못했어요. 서버가 다시 시작됐거나 보관 시간이 지났을 수 있어요. 같은 사진 다시 확인을 누르면 새 요청을 보낼 수 있어요.'),{status:404,reuseRequest:true});}
    if(!error.status&&!error.stale&&!error.recoverable)throw waiting();
    throw error;
   }
  }
  return {submit,recover,stop,get pending(){return active!==null;}};
 }
 return {create};
});
