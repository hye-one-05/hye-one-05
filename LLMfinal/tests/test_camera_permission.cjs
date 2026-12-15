// Camera permission races with virtual time and streams; no browser or device used.
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../web/camera.js'),'utf8'),checks=[];
const flush=async()=>{for(let i=0;i<8;i++)await Promise.resolve();};
function fixture(voice=true){
 let now=0,next=0;const timers=new Map(),nodes=new Map(),events=new Map(),requests=[],spoken=[];
 function node(id){
  if(nodes.has(id))return nodes.get(id);
  const listeners=new Map(),value={id,textContent:'',hidden:false,disabled:false,checked:true,open:false,value:'',srcObject:null,
   classList:{toggle(){}},setAttribute(){},getClientRects:()=>[{}],focus(){},getContext:()=>({}),
   append(){},replaceChildren(){},play:async()=>{},click(){value.clicks=(value.clicks||0)+1;return value.onclick?.();},
   addEventListener:(event,fn)=>{if(!listeners.has(event))listeners.set(event,[]);listeners.get(event).push(fn);},
   showModal(){value.open=true;},close(){value.open=false;for(const fn of listeners.get('close')||[])fn();}};
  nodes.set(id,value);return value;
 }
 const app={epoch:1,working:false,voiceState:'ended',speakText:text=>spoken.push(text),stopSpeaking(){},analyzeFile(){throw Error('Unexpected analysis');}};
 const context={console,DOMException,Uint8Array,AbortController,Date:{now:()=>now},
  EyesApp:app,EyesAccess:{automatic:()=>voice,cameraControls:()=> '카메라 다시 연결 및 사진 선택 버튼'},
  document:{getElementById:node,activeElement:null,addEventListener(){},querySelector:()=>null,createElement:node},
  navigator:{mediaDevices:{getUserMedia:options=>new Promise((resolve,reject)=>requests.push({options,resolve,reject})),enumerateDevices:async()=>[],addEventListener(){}}},
  addEventListener:(name,fn)=>{if(!events.has(name))events.set(name,[]);events.get(name).push(fn);},
  setTimeout:(fn,ms)=>{const id=++next;timers.set(id,{fn,at:now+ms});return id;},clearTimeout:id=>timers.delete(id),
  setInterval:()=>++next,clearInterval(){}};
 context.window=context;vm.runInNewContext(source,context,{filename:'web/camera.js'});
 for(const fn of events.get('eyes-ready')||[])fn();
 return {app,nodes,requests,spoken,camera:context.EyesCamera,
  advance(ms){now+=ms;for(const [id,timer] of [...timers])if(timer.at<=now){timers.delete(id);timer.fn();}},
  get pendingTimers(){return timers.size;}};
}
function media(id){
 const track={readyState:'live',stops:0,addEventListener(){},getSettings:()=>({deviceId:id}),stop(){this.stops++;this.readyState='ended';}};
 return {id,track,getTracks:()=>[track],getVideoTracks:()=>[track]};
}
(async()=>{
 const timed=fixture(),pending=timed.camera.open();
 assert.equal(timed.requests.length,1);assert.equal(timed.requests[0].options.audio,false);
 timed.advance(14999);await flush();assert.equal(timed.nodes.get('camera-retry').disabled,true);
 timed.advance(1);await pending;
 assert.match(timed.nodes.get('camera-status').textContent,/권한 응답이 늦어/);
 assert.match(timed.spoken.at(-1),/다시 연결.*사진 선택/);
 assert.equal(timed.nodes.get('camera-retry').hidden,false);assert.equal(timed.nodes.get('camera-retry').disabled,false);
 assert.equal(timed.nodes.get('camera-capture').disabled,true);assert.equal(timed.pendingTimers,0);
 checks.push('Unanswered permission recovers at 15 seconds with a retry and spoken photo-selection alternative.');
 const retry=timed.nodes.get('camera-retry').onclick(),fresh=media('fresh');timed.requests[1].resolve(fresh);await retry;
 assert.equal(timed.nodes.get('camera-video').srcObject,fresh);assert.equal(timed.nodes.get('camera-capture').disabled,false);
 const late=media('late');timed.requests[0].resolve(late);await flush();
 assert.equal(late.track.stops,1);assert.equal(fresh.track.stops,0);assert.equal(timed.nodes.get('camera-video').srcObject,fresh);
 checks.push('A late permission after timeout releases its own stream without stopping the successful retry.');timed.camera.close();assert.equal(fresh.track.stops,1);

 const rejected=fixture(false),denied=rejected.camera.open();rejected.requests[0].reject(new DOMException('Denied','NotAllowedError'));await denied;
 assert.match(rejected.nodes.get('camera-status').textContent,/카메라 권한이 꺼져/);assert.equal(rejected.pendingTimers,0);assert.equal(rejected.spoken.length,0);
 checks.push('Permission denial keeps its specific recovery text and screen mode stays silent.');

 const closed=fixture(),closing=closed.camera.open();closed.camera.close();const closedMedia=media('closed');closed.requests[0].resolve(closedMedia);await closing;
 assert.equal(closedMedia.track.stops,1);assert.equal(closed.nodes.get('camera-video').srcObject,null);assert.equal(closed.pendingTimers,0);
 checks.push('Permission allowed after closing the dialog is released immediately.');

 const switched=fixture(),older=switched.camera.open(),newer=switched.camera.open(),active=media('active');
 switched.requests[1].resolve(active);await newer;switched.advance(15000);await older;
 assert.equal(switched.nodes.get('camera-video').srcObject,active);assert.equal(active.track.stops,0);
 const stale=media('stale');switched.requests[0].resolve(stale);await flush();
 assert.equal(stale.track.stops,1);assert.equal(active.track.stops,0);assert.equal(switched.pendingTimers,0);switched.camera.close();
 checks.push('A superseded permission timeout and late stream cannot interrupt a newer connection.');

 const fallback=fixture(),waiting=fallback.camera.open();fallback.advance(15000);await waiting;fallback.nodes.get('camera-fallback').click();
 assert.equal(fallback.nodes.get('camera-dialog').open,false);assert.equal(fallback.nodes.get('camera-input').clicks,1);
 checks.push('The timeout fallback closes the camera and opens the existing photo input.');
 console.log(JSON.stringify({passed:true,checks:checks.length,real_camera_microphone_used:false,new_api_calls:0}));
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
