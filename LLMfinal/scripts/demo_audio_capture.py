"""Local speaker loopback only. Never records a microphone."""
import json,sys,time,wave,winsound
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.local/video-tools/python'))
import pyaudiowpatch as audio

out=Path(sys.argv[1]).resolve();out.mkdir(parents=True,exist_ok=True)
silence=out/'silence.wav'
with wave.open(str(silence),'wb') as f:
 f.setnchannels(2);f.setsampwidth(2);f.setframerate(48000);f.writeframes(b'\x00'*48000*4)
with audio.PyAudio() as p:
 device=p.get_default_wasapi_loopback();rate=int(device['defaultSampleRate']);channels=min(2,int(device['maxInputChannels']))
 assert device.get('isLoopbackDevice') and channels>0
 winsound.PlaySound(str(silence),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_LOOP)
 frames=0;first=None
 try:
  with wave.open(str(out/'actual_service_audio.wav'),'wb') as f:
   f.setnchannels(channels);f.setsampwidth(2);f.setframerate(rate)
   stream=p.open(format=audio.paInt16,channels=channels,rate=rate,input=True,input_device_index=device['index'],frames_per_buffer=1024)
   while not (out/'audio.stop').exists() and (first is None or time.time()-first<620):
    data=stream.read(1024,exception_on_overflow=False)
    if first is None:
     first=time.time();(out/'audio_ready.json').write_text(json.dumps({'started_wall_ms':round(first*1000),'rate':rate,'channels':channels,'microphone_recorded':False,'loopback_device':device['name']}),encoding='utf-8')
    f.writeframesraw(data);frames+=len(data)//(channels*2)
   stream.stop_stream();stream.close()
 finally:winsound.PlaySound(None,winsound.SND_PURGE)
 (out/'audio_finished.json').write_text(json.dumps({'frames':frames,'seconds':frames/rate,'microphone_recorded':False}),encoding='utf-8')
