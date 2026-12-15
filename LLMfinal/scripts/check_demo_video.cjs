const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url');
const {chromium}=require(path.join(process.env.EYES_NODE_MODULES||path.resolve(path.dirname(process.execPath),'../node_modules'),'playwright'));
const root=path.resolve(__dirname,'..'),out=path.join(root,'output/demo/20261125');
(async()=>{const browser=await chromium.launch({channel:'chrome',headless:true}),p=await browser.newPage({viewport:{width:1280,height:1080}});const errors=[];p.on('pageerror',e=>errors.push(e.message));
 try{
  const metadata=JSON.parse(fs.readFileSync(path.join(out,'recording_metadata.json'),'utf8'));assert.equal(metadata.new_model_calls,0);assert.equal(metadata.checks.length,5);
  await p.goto(pathToFileURL(path.join(out,'index.html')).href);await p.waitForFunction(()=>document.querySelector('video').readyState>=1);
  const info=await p.locator('video').evaluate(v=>({duration:v.duration,width:v.videoWidth,height:v.videoHeight}));assert(info.duration>60);assert.deepEqual([info.width,info.height],[1280,720]);
  await p.locator('video').evaluate(v=>{v.muted=true;return v.play();});await p.waitForTimeout(1500);assert(await p.locator('video').evaluate(v=>v.currentTime>1&&!v.error));await p.locator('video').evaluate(v=>v.pause());
  const frames=[];for(const [i,marker] of metadata.markers.entries()){
   const at=Math.min(info.duration-.5,marker.seconds+4);await p.locator('video').evaluate((v,t)=>{v.currentTime=t;},at);await p.waitForFunction(t=>{const v=document.querySelector('video');return !v.seeking&&Math.abs(v.currentTime-t)<.2;},at);await p.waitForTimeout(150);
   const target=path.join(root,'output/screenshots',`demo-ready-frame-${i+1}.png`);await p.locator('video').screenshot({path:target});frames.push({chapter:marker.title,at,screenshot:path.relative(root,target)});
  }
  assert.deepEqual(errors,[]);const result={passed:true,...info,frames,local_html_playback_verified:true,muted_playback_verified:true,actual_audio_hearing_verified:false,scope:'Decoded WEBM in installed headless Chrome from a local HTML file; chapter screenshots manually reviewed separately.'};fs.writeFileSync(path.join(out,'playback_review.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({passed:true,duration_seconds:info.duration,chapters:frames.length}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
