const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {createController}=require('../web/speech_output.js');
const ko={name:'Korean local',lang:'ko-KR',localService:true},checks=[];
function test(name,fn){fn();checks.push(name);}
function fixture(initial=[ko]){
 let now=0,next=0,items=initial;const tasks=new Map(),listeners=new Set(),spoken=[],statuses=[];
 const synth={getVoices:()=>items,speak:u=>spoken.push(u),cancel(){this.cancels++;},cancels:0,
  addEventListener:(name,fn)=>listeners.add(fn),removeEventListener:(name,fn)=>listeners.delete(fn),
  paused:false,resume(){this.paused=false;this.resumes=(this.resumes||0)+1;},pause(){this.pauses=(this.pauses||0)+1;}};
 const env={speechSynthesis:synth,SpeechSynthesisUtterance:class{constructor(text){this.text=text;}},
  setTimeout(fn,ms){const id=++next;tasks.set(id,{fn,at:now+ms});return id;},clearTimeout:id=>tasks.delete(id)};
 const controller=createController(env,s=>statuses.push(s),{voiceWaitMs:10,startTimeoutMs:30});
 return {env,synth,spoken,statuses,controller,listeners,load(value){items=value;listeners.forEach(fn=>fn());},
  tick(ms){const end=now+ms;for(;;){const due=[...tasks].filter(([id,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];if(!due)break;now=due[1].at;tasks.delete(due[0]);due[1].fn();}now=end;}};
}
test('local Korean voice has priority over remote default',()=>{const f=fixture([{...ko,name:'Remote',default:true,localService:false},ko]);f.controller.speak('안내');assert.equal(f.spoken[0].voice,ko);f.spoken[0].onstart();f.tick(100);assert.equal(f.statuses.at(-1).state,'speaking');f.spoken[0].onend();assert.equal(f.statuses.at(-1).state,'ended');});
test('late Korean voices start exactly once',()=>{const f=fixture([]);f.controller.speak('안내');assert.equal(f.spoken.length,0);f.load([ko]);f.spoken[0].onstart();f.tick(100);assert.equal(f.spoken.length,1);});
test('Konkani is not incorrectly selected as Korean',()=>{const f=fixture([{name:'Konkani',lang:'kok-IN'}]);assert.equal(f.controller.inspect().state,'missing_korean');f.controller.speak('안내');f.tick(10);assert.equal(f.spoken[0].voice,undefined);assert.equal(f.spoken[0].lang,'ko-KR');});
test('stop discards a pending voice-list request',()=>{const f=fixture([]);f.controller.speak('개인 안내');f.controller.stop();f.load([ko]);f.tick(100);assert.equal(f.spoken.length,0);});
test('only newest request survives a delayed voice list',()=>{const f=fixture([]);f.controller.speak('첫 안내');f.controller.speak('새 안내');f.load([ko]);assert.deepEqual(f.spoken.map(u=>u.text),['새 안내']);});
test('stale end and error callbacks cannot replace current status',()=>{const f=fixture();f.controller.speak('이전');const old=f.spoken[0];f.controller.speak('현재');f.spoken[1].onstart();const n=f.statuses.length;old.onend();old.onerror({error:'not-allowed'});assert.equal(f.statuses.length,n);});
test('voice-list exceptions do not escape into camera controls',()=>{const f=fixture();f.synth.getVoices=()=>{throw Error('unavailable');};assert.equal(f.controller.speak('안내'),false);assert.equal(f.statuses.at(-1).state,'error');});
test('constructor exceptions become a visible recovery message',()=>{const f=fixture();f.env.SpeechSynthesisUtterance=class{constructor(){throw Error('unavailable');}};assert.doesNotThrow(()=>f.controller.speak('안내'));assert.equal(f.spoken.length,0);assert.equal(f.statuses.at(-1).state,'error');});
test('voice-property failure cannot interrupt camera code',()=>{const f=fixture();f.env.SpeechSynthesisUtterance=class{set voice(value){throw Error('invalid voice');}};assert.doesNotThrow(()=>f.controller.speak('안내'));assert.equal(f.spoken.length,0);assert.match(f.statuses.at(-1).message,/설정하지 못/);});
test('speak exceptions are reported without retrying',()=>{const f=fixture();let calls=0;f.synth.speak=()=>{calls++;throw Error('failed');};f.controller.speak('안내');f.tick(100);assert.equal(calls,1);assert.equal(f.statuses.at(-1).state,'error');});
test('cancel exceptions cannot prevent resource cleanup by caller',()=>{const f=fixture();f.synth.cancel=()=>{throw Error('failed');};assert.equal(f.controller.stop(),false);assert.equal(f.controller.speak('안내'),false);assert.equal(f.spoken.length,0);assert(f.synth.pauses>0);});
test('unsupported synthesis has a text fallback',()=>{const f=fixture();f.env.SpeechSynthesisUtterance=undefined;assert.equal(f.controller.speak('안내'),false);assert.equal(f.statuses.at(-1).state,'unsupported');});
test('voice-list wait is bounded and fallback is labelled',()=>{const f=fixture([]);f.controller.speak('안내');f.tick(10);assert.equal(f.spoken.length,1);assert.match(f.statuses.at(-1).message,/기본 음성/);});
test('missing start event cancels queued speech and ignores late start',()=>{const f=fixture();f.controller.speak('안내');const old=f.spoken[0];f.tick(30);assert.match(f.statuses.at(-1).message,/시작을 확인하지/);const n=f.statuses.length;old.onstart();old.onend();assert.equal(f.statuses.length,n);});
test('browser autoplay refusal explains the next action',()=>{const f=fixture();f.controller.speak('안내');f.spoken[0].onerror({error:'not-allowed'});f.tick(100);assert.match(f.statuses.at(-1).message,/직접 눌러/);assert.equal(f.spoken.length,1);});
test('missing language and audio device have distinct recovery messages',()=>{for(const [error,text] of [['language-unavailable','한국어 음성'],['audio-hardware','스피커'],['audio-busy','사용 중']]){const f=fixture();f.controller.speak('안내');f.spoken[0].onerror({error});assert(f.statuses.at(-1).message.includes(text));}});
test('unexpected engine interruption does not claim successful completion',()=>{const f=fixture();f.controller.speak('안내');f.spoken[0].onerror({error:'interrupted'});assert.equal(f.statuses.at(-1).state,'stopped');});
test('empty text does not cancel existing speech',()=>{const f=fixture();f.controller.speak('안내');const n=f.synth.cancels;assert.equal(f.controller.speak(' '),false);assert.equal(f.synth.cancels,n);});
test('paused engine resumes on a new explicit speech request',()=>{const f=fixture();f.synth.paused=true;f.controller.speak('안내');assert.equal(f.synth.resumes,1);});
test('dispose removes voice listener and pending requests',()=>{const f=fixture([]);f.controller.speak('안내');f.controller.dispose();f.load([ko]);f.tick(100);assert.equal(f.listeners.size,0);assert.equal(f.spoken.length,0);});
const directory=path.resolve(__dirname,'../experiments/speech_readiness');fs.mkdirSync(directory,{recursive:true});fs.writeFileSync(path.join(directory,'unit.json'),JSON.stringify({checks,new_api_calls:0,scope:'Deterministic simulated speech engine and timers, not actual speaker or microphone testing.'},null,2));console.log(JSON.stringify({passed:true,checks:checks.length}));
