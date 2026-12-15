"""Trim a real UI recording and mux its actual speaker audio. No synthesized results."""
import json,math,shutil,subprocess,sys,wave
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.local/video-tools/python'))
import imageio_ffmpeg,numpy as np,cv2
folder=Path(sys.argv[1]).resolve();m=json.loads((folder/'session.json').read_text(encoding='utf-8'))
ff=imageio_ffmpeg.get_ffmpeg_exe();video=Path(m['raw_video']);audio=folder/'actual_service_audio.wav'
capture=cv2.VideoCapture(str(video));fps=capture.get(cv2.CAP_PROP_FPS) or 25
guess=max(0,(m['marker_start_wall_ms']-m['video_origin_wall_ms'])/1000)
capture.set(cv2.CAP_PROP_POS_MSEC,max(0,guess-5)*1000)
marked=[];frames=0
while frames<20*fps:
 ok,im=capture.read()
 if not ok:break
 roi=im[:20,:20];b,g,r=[float(roi[:,:,i].mean()) for i in range(3)]
 if r>180 and b>180 and g<90:marked.append(capture.get(cv2.CAP_PROP_POS_MSEC)/1000)
 elif marked and frames>10:break
 frames+=1
capture.release()
if not marked:raise RuntimeError('Start marker was not found; keep raw files and check the trim manually.')
start=max(marked)+1/fps
ready=json.loads((folder/'audio_ready.json').read_text(encoding='utf-8'))
audio_trim=max(0,(m['marker_end_wall_ms']-ready['started_wall_ms'])/1000)
with wave.open(str(audio),'rb') as f:
 rate=f.getframerate();channels=f.getnchannels();samples=np.frombuffer(f.readframes(f.getnframes()),dtype=np.int16).astype(np.float32)/32768
peak=float(np.max(np.abs(samples))) if samples.size else 0;rms=float(np.sqrt(np.mean(samples*samples))) if samples.size else 0
gain=min(3,.9/peak) if peak>0 else 1
dur=max(1,(m['finished_wall_ms']-m['marker_end_wall_ms'])/1000)
chapters=[]
for event in m.get('markers',[]):
 t=(event['wall_ms']-m['marker_end_wall_ms'])/1000
 if 0<=t<dur and (not chapters or event['title']!=chapters[-1]['title']):chapters.append({'t':t,'title':event['title']})
if not chapters or chapters[0]['t']>1:chapters.insert(0,{'t':0,'title':'EYES 서비스 시연 · 도도한 나쵸 1종'})
font=ROOT/'assets/fonts/Paperlogy-5Medium.ttf'
shutil.copyfile(font,folder/'font.ttf')
filters=['scale=1792:1008','pad=1920:1080:64:0:color=0xf7f6f0','drawbox=x=64:y=1008:w=1792:h=3:color=0xfec604:t=fill']
for i,e in enumerate(chapters):
 end=chapters[i+1]['t'] if i+1<len(chapters) else dur
 (folder/f'caption_{i}.txt').write_text(e['title'],encoding='utf-8')
 filters.append(f"drawtext=fontfile=font.ttf:textfile=caption_{i}.txt:fontcolor=0x262626:fontsize=27:x=(w-tw)/2:y=1030:enable='between(t,{e['t']:.3f},{end:.3f})'")
(folder/'video_filter.txt').write_text(','.join(filters),encoding='utf-8')
output=folder/'EYES_도도한나쵸_실물시연.mp4'
args=[ff,'-hide_banner','-y','-ss',str(start),'-i',str(video),'-ss',str(audio_trim),'-i',str(audio),'-t',str(dur),'-map','0:v:0','-map','1:a:0','-vf',','.join(filters),'-af',f'volume={gain:.4f},alimiter=limit=0.95','-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-r','25','-c:a','aac','-b:a','160k','-movflags','+faststart',str(output)]
with (folder/'encode.log').open('w',encoding='utf-8') as log:subprocess.run(args,cwd=folder,stdout=log,stderr=log,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
probe=subprocess.run([ff,'-v','error','-i',str(output),'-f','null','-'],capture_output=True,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
if probe.returncode:raise RuntimeError(probe.stderr[:200])
dest=Path.home()/'Desktop'/'EYES_도도한나쵸_실물시연.mp4'
if dest.exists():dest=dest.with_name('EYES_도도한나쵸_실물시연_'+folder.name+'.mp4')
shutil.copyfile(output,dest)
report={'file':dest.as_posix(),'run_copy':output.as_posix(),'duration_seconds':dur,'video_start_seconds':start,'audio_trim_seconds':audio_trim,'audio_peak':peak,'audio_rms':rms,'actual_audio_detected':peak>.001,'microphone_recorded':False,'camera_emulated':False,'api_attempt_delta':m.get('api_attempt_delta'),'chapters':chapters,'decode_passed':True,'scope':'Actual website, native physical camera and browser TTS. User operates login and profile; no fabricated analysis responses.'}
(folder/'production.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
