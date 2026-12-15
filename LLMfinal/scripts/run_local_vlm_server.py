"""Start/stop only an owned, hash-verified, offline CPU comparison server."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import psutil

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes.runtime import cache_runtime_root

EXPECTED={
 'ggml-org/Qwen3.5-0.8B-GGUF': {
  'Qwen3.5-0.8B-Q8_0.gguf': '49738991d8d1441056f9048043a518bf61ff8c83bb51eed9b621358f7797da30',
  'mmproj-Qwen3.5-0.8B-Q8_0.gguf': '6c956be1be0cedf25f0c0452c0ec3d084608a5207ffca064f28ced88ace4d84d'},
 'Qwen/Qwen3-VL-2B-Instruct-GGUF': {
  'Qwen3VL-2B-Instruct-Q4_K_M.gguf': '089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae',
  'mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf': 'f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82'}}


def read(path):return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
 digest=hashlib.sha256()
 with path.open('rb') as file:
  for chunk in iter(lambda:file.read(8*1024*1024),b''):digest.update(chunk)
 return digest.hexdigest()


def write(path,data):
 path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def stop_owned(record):
 try:process=psutil.Process(record['pid'])
 except psutil.NoSuchProcess:return False
 if abs(process.create_time()-record['process_create_time'])>.1:
  raise ValueError('PID was reused; refusing to stop another process.')
 if Path(process.exe()).resolve()!=Path(record['executable']).resolve():
  raise ValueError('Executable mismatch; refusing to stop another process.')
 if process.cmdline()!=record['argv']:
  raise ValueError('Command mismatch; refusing to stop another process.')
 process.terminate()
 try:process.wait(timeout=8)
 except psutil.TimeoutExpired:process.kill();process.wait(timeout=5)
 return True


def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--metadata',type=Path,default=ROOT/'.local/model_comparison/small_model_setup.json')
 parser.add_argument('--record',type=Path,required=True)
 parser.add_argument('--alias',default='qwen3.5-0.8b-q8')
 parser.add_argument('--context',type=int,default=16384)
 parser.add_argument('--image-tokens',type=int,default=4096)
 parser.add_argument('--cache-type-k',choices=['f16','q8_0'],default='f16')
 parser.add_argument('--cache-type-v',choices=['f16','q8_0'],default='f16')
 parser.add_argument('--port',type=int,default=8865)
 parser.add_argument('--stop',action='store_true')
 args=parser.parse_args();record_path=args.record.resolve()
 if not record_path.is_relative_to((ROOT/'experiments').resolve()):raise ValueError('Keep launch records in project experiments.')
 if args.stop:
  record=read(record_path);record.update(stopped=stop_owned(record));write(record_path,record);print(json.dumps({'stopped':record['stopped']}));return
 if record_path.exists():raise ValueError('Choose a new launch record; never replace an owned running-server record.')
 if args.context not in {8192,12288,16384} or args.image_tokens not in {1024,2048,4096}:raise ValueError('Choose bounded resource settings.')
 metadata=read(args.metadata)
 if not metadata.get('models_ready'):raise ValueError('Model files are not fully downloaded and verified yet.')
 target=(ROOT/'.local/model_comparison').resolve()
 paths=[Path(metadata[key]).resolve() for key in ['server_executable','model_path','projector_path']]
 if any(not p.is_relative_to(target) or not p.is_file() for p in paths):raise ValueError('Only comparison-owned local files are allowed.')
 executable,model,projector=paths
 if sha(executable)!=metadata['server_executable_sha256']:raise ValueError('Server executable checksum mismatch.')
 expected=EXPECTED[metadata['repository']]
 for path in [model,projector]:
  if sha(path)!=expected[path.name]:raise ValueError('Model checksum mismatch.')
 if psutil.virtual_memory().available<1200*1024*1024:raise ValueError('Less than 1.2GB available RAM; not starting inference.')
 alias_root=cache_runtime_root();actual_local=(ROOT/'.local').resolve()
 executable_alias=alias_root/executable.relative_to(actual_local)
 model_alias=alias_root/model.relative_to(actual_local);projector_alias=alias_root/projector.relative_to(actual_local)
 port=None
 for candidate in range(args.port,args.port+10):
  with socket.socket() as sock:
   try:sock.bind(('127.0.0.1',candidate));port=candidate;break
   except OSError:continue
 if port is None:raise ValueError('No free comparison port; other services were not stopped.')
 argv=[str(executable_alias),'-m',str(model_alias),'--mmproj',str(projector_alias),
       '--alias',args.alias,'--threads','6','--threads-batch','6','--ctx-size',str(args.context),
       '--parallel','1','--host','127.0.0.1','--port',str(port),'--n-gpu-layers','0','--no-mmproj-offload',
       '--batch-size','512','--ubatch-size','256','--image-max-tokens',str(args.image_tokens),
       '--cache-type-k',args.cache_type_k,'--cache-type-v',args.cache_type_v,
       '--offline','--jinja','--no-webui','--chat-template-kwargs','{"enable_thinking":false}']
 stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')
 logs=target/'logs';logs.mkdir(parents=True,exist_ok=True)
 stdout=logs/(stamp+'.stdout.log');stderr=logs/(stamp+'.stderr.log')
 env=dict(os.environ)
 for name in ['GEMINI_API_KEY','HACCP_API_KEY','HF_TOKEN','HUGGING_FACE_HUB_TOKEN']:env.pop(name,None)
 started=time.perf_counter()
 flags=(subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name=='nt' else 0
 with stdout.open('wb') as out,stderr.open('wb') as err:
  process=subprocess.Popen(argv,cwd=executable_alias.parent,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=err,creationflags=flags)
 owned=psutil.Process(process.pid)
 record={'at_utc':datetime.now(timezone.utc).isoformat(),'pid':process.pid,'process_create_time':owned.create_time(),
         'executable':str(executable),'argv':argv,'url':f'http://127.0.0.1:{port}','alias':args.alias,
         'model_repository':metadata['repository'],'revision':metadata['revision'],
         'model_sha256':sha(model),'projector_sha256':sha(projector),
         'runtime_metadata_path':str(args.metadata.resolve()),'runtime_metadata_sha256':sha(args.metadata),
         'context_tokens':args.context,'image_max_tokens':args.image_tokens,'threads':6,'parallel':1,
         'cache_type_k':args.cache_type_k,'cache_type_v':args.cache_type_v,
         'cpu_only':True,'thinking_enabled':False,'stdout':str(stdout),'stderr':str(stderr),'ready':False,
         'loading_seconds':None,'peak_observed_loading_rss_bytes':0}
 write(record_path,record)
 low_memory_at=None
 while time.perf_counter()-started<180:
  if process.poll() is not None:record['failure']='server_exited';break
  try:
   record['peak_observed_loading_rss_bytes']=max(record['peak_observed_loading_rss_bytes'],owned.memory_info().rss)
   available=psutil.virtual_memory().available
  except psutil.Error:record['failure']='process_unavailable';break
  if available<192*1024*1024:
   if low_memory_at is None:low_memory_at=time.perf_counter()
  else:low_memory_at=None
  if record['peak_observed_loading_rss_bytes']>3*1024**3 or (low_memory_at and time.perf_counter()-low_memory_at>5):
   record['failure']='memory_limit';process.terminate();process.wait(timeout=8);break
  try:
   with urllib.request.urlopen(record['url']+'/health',timeout=1) as response:health=json.load(response)
   if health.get('status')=='ok':record['ready']=True;break
  except (OSError,ValueError):pass
  time.sleep(.3)
 record['loading_seconds']=round(time.perf_counter()-started,3)
 if not record['ready'] and process.poll() is None:
  record['failure']=record.get('failure','startup_timeout');process.terminate();process.wait(timeout=8)
 write(record_path,record)
 print(json.dumps({key:record.get(key) for key in ['url','pid','ready','loading_seconds','peak_observed_loading_rss_bytes','failure']},ensure_ascii=False))
 if not record['ready']:raise SystemExit(1)


if __name__=='__main__':main()
