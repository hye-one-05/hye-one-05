"""Zero-network paired timing of the original 12 front photos, using frozen v4/v5 code."""
import argparse,csv,ctypes,hashlib,importlib,json,math,os,platform,shutil,socket,statistics,subprocess,sys,threading,time,types
from contextlib import ExitStack
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
os.environ['EYES_OFFLINE_DEMO']='1'
os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
sys.path.insert(0,str(ROOT/'src'))

def now():return datetime.now(timezone.utc).isoformat()
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,value):
 p.parent.mkdir(parents=True,exist_ok=True)
 temp=p.with_name(p.name+'.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(p)
def distribution(values):
 if not values:return {'n':0}
 return {'n':len(values),'mean_seconds':statistics.mean(values),'median_seconds':statistics.median(values),'min_seconds':min(values),'max_seconds':max(values)}
def cache_hashes():return {p.relative_to(ROOT/'.local/cache').as_posix():digest(p) for p in sorted((ROOT/'.local/cache').rglob('*.json'))}
class EmptyOCRCache:
 def __init__(self,path):self.path=path
 def __truediv__(self,key):return self.path/key if str(key).replace('\\','/').startswith('cache/') else ROOT/'.local'/key

def load_frozen(label,folder):
 package=types.ModuleType('eyes_timing_'+label);package.__path__=[str(folder)];sys.modules[package.__name__]=package
 config=importlib.import_module(package.__name__+'.config');config.ROOT=ROOT;config.LOCAL=ROOT/'.local'
 return package.__name__,{n:importlib.import_module(package.__name__+'.'+n) for n in ['shopping','ocr','front_latin','ingredient_rows','allergen_rows','privacy','personalization','product_db']}

def power_events(start):
 if os.name!='nt':return {'status':'unavailable','reason':'not Windows'}
 code="$s=[DateTimeOffset]::Parse($env:EYES_BENCH_EVENT_START).LocalDateTime; $e=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Power';StartTime=$s;Id=42,107,506,507} -ErrorAction SilentlyContinue); ConvertTo-Json -InputObject @($e | Select-Object Id,TimeCreated,RecordId,ProviderName) -Compress"
 proc=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],capture_output=True,text=True,encoding='utf-8',env={**os.environ,'EYES_BENCH_EVENT_START':start},creationflags=subprocess.CREATE_NO_WINDOW,timeout=30)
 try:events=json.loads(proc.stdout.strip() or '[]')
 except ValueError:return {'status':'unavailable','reason':'event output parse failed'}
 return {'status':'checked','standby_event_count':len(events),'events':events,'command_exit':proc.returncode}

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--directory',required=True);args=parser.parse_args()
 out=(ROOT/args.directory).resolve();assert out.is_relative_to((ROOT/'experiments/front12_timing_20261129').resolve())
 out.mkdir(parents=True,exist_ok=False)
 started=now();phase_state={'state':'preflight','started_at_utc':started};rows=[];blocked=[];stop=threading.Event()
 dump(out/'progress.json',phase_state)
 def deny_network(*a,**kw):blocked.append({'at':now(),'kind':'network'});raise RuntimeError('Benchmark forbids every network connection')
 def deny_model(*a,**kw):blocked.append({'at':now(),'kind':'model'});raise RuntimeError('Benchmark forbids VLM calls and extraction cache replay')
 def watchdog():
  while not stop.wait(3):
   if phase_state.get('state')=='measuring' and time.perf_counter()-phase_state['perf_start']>180:
    dump(out/'timeout.json',{'at':now(),'case':phase_state,'timeout_seconds':180,'rows_completed':len(rows)})
    print('TIMEOUT: observation retained; this run is incomplete.',flush=True);os._exit(124)
 threading.Thread(target=watchdog,daemon=True).start()
 dataset=json.loads((ROOT/'experiments/front_auto_v2/dataset.json').read_text(encoding='utf-8'))[:12]
 assert len(dataset)==12 and all(c['split'] in ['development','extra_source'] for c in dataset)
 for c in dataset:assert digest(ROOT/c['path'])==c['image_sha256'],c['name']
 banana=json.loads((ROOT/'experiments/front_refine_v5/comparison_release/shared_engine_timing/frozen_config.json').read_text(encoding='utf-8'))
 paths={'before':ROOT/'experiments/front_refine_v5/before/source_snapshot/src/eyes','after':ROOT/'experiments/front_refine_v5/comparison_release/after/source_snapshot/eyes'}
 source_hashes={}
 for phase,folder in paths.items():
  target=out/'source_snapshot'/phase/'eyes';target.mkdir(parents=True)
  for p in sorted(folder.glob('*.py')):
   key=p.relative_to(ROOT).as_posix() if phase=='before' else 'src/eyes/'+p.name
   assert digest(p)==banana['source_hashes'][key],('Snapshot differs from original banana comparator',phase,p.name)
   source_hashes[p.relative_to(ROOT).as_posix()]=digest(p);shutil.copyfile(p,target/p.name)
 models=ROOT/'.local/models/paddlex/official_models'
 assets=[models/name/file for name in ['PP-OCRv5_mobile_det','korean_PP-OCRv5_mobile_rec','en_PP-OCRv5_mobile_rec'] for file in ['inference.json','inference.pdiparams']]
 assert all(p.is_file() and p.stat().st_size>0 for p in assets),'Installed OCR models missing; downloads are not allowed.'
 data_paths=sorted((ROOT/'data/products').glob('*.json'))
 data_hashes={p.relative_to(ROOT).as_posix():digest(p) for p in data_paths}
 model_hashes={p.relative_to(ROOT).as_posix():digest(p) for p in assets}
 frozen={'client_date':'2026-11-29','started_at_utc':started,'protocol':'12 original photos; two repeats per photo and method; serial; shared OCR predictor objects; AB/BA counterbalanced per product across two rounds; no OCR output cache; model load and synthetic warmup excluded; same virtual profile',
  'aggregate_definition':'Primary mean and median across the 12 product-level means of two completed observations. Pooled 24-observation mean/median also reported separately.',
  'profile':{'allergens':['우유','땅콩','밀']},'planned_observations':48,'cases':dataset,'source_hashes':source_hashes,'data_hashes':data_hashes,'model_hashes':model_hashes,
  'python':platform.python_version(),'platform':platform.platform(),'cpu_threads_per_predictor':4,'cpu_logical_count':os.cpu_count(),'script_sha256':digest(Path(__file__)),'per_observation_timeout_seconds':180,
  'scope':'Known public front development photos; OCR/DB application path only, no VLM/network, no independent human or physical-camera accuracy claim; background load uncontrolled.'}
 dump(out/'frozen_config.json',frozen)
 with ExitStack() as stack:
  stack.enter_context(patch.object(socket.socket,'connect',deny_network));stack.enter_context(patch.object(socket.socket,'connect_ex',deny_network));stack.enter_context(patch('socket.create_connection',deny_network))
  from eyes import ocr,front_latin,ingredient_rows
  from eyes.budget import summary
  before_cache=cache_hashes();budget_before=summary()['generation_attempts']
  packages={phase:load_frozen(phase,out/'source_snapshot'/phase/'eyes') for phase in ['before','after']}
  for phase,(prefix,modules) in packages.items():
   stack.enter_context(modules['privacy'].retention_scope(False))
   for attr in ['gemini.request_json','baselines.request_json','pipeline.generate_observation','pipeline.extract_image']:
    stack.enter_context(patch(prefix+'.'+attr,side_effect=deny_model))
  phase_state.update(state='initializing');dump(out/'progress.json',phase_state)
  engines=[];initialization={}
  for name,loader in [('korean',ocr._load_engine),('english',front_latin._load),('korean_recognizer',ingredient_rows._load_recognizer)]:
   t=time.perf_counter();engines.append(loader());initialization[name]=time.perf_counter()-t
  for phase,(_,modules) in packages.items():
   modules['ocr']._engine=engines[0];modules['front_latin']._engine=engines[1];modules['ingredient_rows']._recognizer=engines[2]
   assert len(modules['product_db'].load_products())==605
  from PIL import Image,ImageDraw
  import numpy as np
  warm=Image.new('RGB',(400,220),'white');ImageDraw.Draw(warm).text((35,90),'EYES TEST 2026',fill='black')
  t=time.perf_counter();list(engines[0].predict(np.asarray(warm)[:,:,::-1]))
  for engine in engines[1:]:list(engine.predict([np.full((48,160,3),255,dtype='uint8')],batch_size=1))
  initialization['synthetic_warmup']=time.perf_counter()-t
  dump(out/'initialization.json',initialization)
  print(json.dumps({'event':'ready','planned_observations':48,'models_loaded':3,'new_network_connections':0}),flush=True)
  try:
   for repeat in range(2):
    for i,case in enumerate(dataset):
     order=['before','after'] if (i+repeat)%2==0 else ['after','before']
     for phase in order:
      _,mods=packages[phase];profile=mods['personalization'].Profile(allergens=frozen['profile']['allergens'])
      proxy=EmptyOCRCache(out/'empty_cache'/phase/str(repeat)/str(i))
      with ExitStack() as local:
       for name in ['ocr','front_latin','ingredient_rows','allergen_rows']:local.enter_context(patch.object(mods[name],'LOCAL',proxy))
       phase_state.update(state='measuring',phase=phase,repeat=repeat+1,case_index=i,product=case['name'],completed=len(rows),perf_start=time.perf_counter())
       dump(out/'progress.json',{k:v for k,v in phase_state.items() if k!='perf_start'})
       at=now();cpu=time.process_time();start=time.perf_counter()
       try:
        answer,facts=mods['shopping'].analyze((ROOT/case['path']).read_bytes(),profile,allow_generation=False)
        elapsed=time.perf_counter()-start;record=facts[-1].get('catalog_record') or {}
        row={'status':'complete','actual_id':record.get('id'),'source_mode':answer.get('source_mode'),'candidate_ids':[v['id'] for v in answer.get('front_candidates',[])],'ocr_cache_hit':facts[-1].get('ocr',{}).get('cache_hit')}
       except Exception as error:
        elapsed=time.perf_counter()-start;row={'status':'error','error_type':type(error).__name__,'error':str(error)[:250]}
       row.update(name=case['name'],image_sha256=case['image_sha256'],case_index=i,repeat=repeat+1,phase=phase,order=order,started_at_utc=at,ended_at_utc=now(),seconds=round(elapsed,6),cpu_seconds=round(time.process_time()-cpu,6))
       phase_state.update(state='between_observations');rows.append(row)
       dump(out/'rows.json',rows);print(json.dumps({'done':len(rows),'total':48,**row},ensure_ascii=False),flush=True)
   phase_state.update(state='integrity_check',completed=len(rows));dump(out/'progress.json',phase_state)
   integrity={'source_unchanged':all(digest(ROOT/k)==h for k,h in source_hashes.items()),'product_data_unchanged':all(digest(ROOT/k)==h for k,h in data_hashes.items()),'model_assets_unchanged':all(digest(ROOT/k)==h for k,h in model_hashes.items()),'ocr_cache_unchanged':cache_hashes()==before_cache,'api_generation_attempt_delta':summary()['generation_attempts']-budget_before,'blocked_calls':blocked,'empty_cache_json_writes':len(list((out/'empty_cache').rglob('*.json')))}
  finally:stop.set()
 power=power_events(started);dump(out/'power_check.json',power)
 per_product=[]
 for i,case in enumerate(dataset):
  entry={'index':i,'name':case['name'],'image_sha256':case['image_sha256']}
  for phase in ['before','after']:
   selected=[r for r in rows if r['case_index']==i and r['phase']==phase]
   complete=[r for r in selected if r['status']=='complete']
   entry[phase]={'planned':2,'completed':len(complete),'observations_seconds':[r['seconds'] for r in complete],**distribution([r['seconds'] for r in complete])}
  per_product.append(entry)
 valid=all(v[phase]['completed']==2 for v in per_product for phase in ['before','after'])
 valid=valid and all(integrity[k] for k in ['source_unchanged','product_data_unchanged','model_assets_unchanged','ocr_cache_unchanged']) and integrity['api_generation_attempt_delta']==0 and integrity['empty_cache_json_writes']==0 and not blocked and power.get('standby_event_count')==0
 primary={phase:distribution([p[phase]['mean_seconds'] for p in per_product if p[phase]['completed']==2]) for phase in ['before','after']}
 pooled={phase:distribution([r['seconds'] for r in rows if r['phase']==phase and r['status']=='complete']) for phase in ['before','after']}
 result={'valid_complete_comparison':valid,'started_at_utc':started,'ended_at_utc':now(),'planned_products':12,'planned_observations':48,'completed_observations':sum(r['status']=='complete' for r in rows),'errors':[r for r in rows if r['status']!='complete'],'primary_12_product_mean_statistics':primary,'pooled_24_observation_statistics':pooled,'per_product':per_product,'integrity':integrity,'power_check':power,'initialization_excluded':initialization,'source_scope':frozen['scope'],'aggregate_definition':frozen['aggregate_definition']}
 dump(out/'metrics.json',result)
 with (out/'per_product.csv').open('w',encoding='utf-8-sig',newline='') as stream:
  w=csv.writer(stream);w.writerow(['product','before_1_s','before_2_s','before_product_mean_s','after_1_s','after_2_s','after_product_mean_s'])
  for p in per_product:w.writerow([p['name'],*p['before']['observations_seconds'],p['before'].get('mean_seconds'),*p['after']['observations_seconds'],p['after'].get('mean_seconds')])
 dump(out/'progress.json',{'state':'complete' if valid else 'invalid_or_incomplete','completed':len(rows),'valid':valid,'ended_at_utc':now()})
 print(json.dumps({'valid':valid,'primary':primary,'pooled':pooled,'integrity':integrity,'standby_event_count':power.get('standby_event_count')},ensure_ascii=False),flush=True)
 if not valid:raise SystemExit('Comparison incomplete or integrity check failed; do not present a 12-product aggregate as valid.')

if __name__=='__main__':
 kernel=ctypes.windll.kernel32 if os.name=='nt' else None
 if kernel:kernel.SetThreadExecutionState(0x80000001)
 try:main()
 finally:
  if kernel:kernel.SetThreadExecutionState(0x80000000)
