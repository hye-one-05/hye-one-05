"""Alternating before/after timing using the very same installed OCR predictors."""
import hashlib,importlib,io,json,os,sys,time,types,ctypes
from datetime import datetime,timezone
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
os.environ['EYES_OFFLINE_DEMO']='1';os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
from eyes import shopping,ocr,front_latin,ingredient_rows,privacy
from eyes.personalization import Profile
from eyes.budget import summary
from validate_performance import EmptyOCRCache,distribution,cache_hashes
from verify_current_service import dump,digest
from PIL import Image,ImageDraw
import numpy as np


def main():
    directory=(ROOT/sys.argv[1]).resolve();assert directory.is_relative_to((ROOT/'experiments/front_refine_v5').resolve())
    output=directory/'shared_engine_timing';output.mkdir(parents=True,exist_ok=False)
    base=ROOT/'experiments/front_refine_v5/before/source_snapshot/src/eyes'
    package=types.ModuleType('eyes_before_refine');package.__path__=[str(base)];sys.modules[package.__name__]=package
    old_config=importlib.import_module(package.__name__+'.config');old_config.ROOT=ROOT;old_config.LOCAL=ROOT/'.local'
    modules={name:importlib.import_module(package.__name__+'.'+name) for name in ['shopping','ocr','front_latin','ingredient_rows','privacy','personalization']}
    data=json.loads((ROOT/'experiments/front_auto_v2/dataset.json').read_text(encoding='utf-8'))
    cases=[data[i] for i in [0,4,7,9]] * 2
    sources=[*base.glob('*.py'),*(ROOT/'src/eyes').glob('*.py'),Path(__file__)]
    hashes={p.relative_to(ROOT).as_posix():digest(p) for p in sources}
    dump(output/'frozen_config.json',{'cases':cases,'source_hashes':hashes,'order':'before/after on even case indices, after/before on odd; serial; same predictor objects, warmup excluded, all OCR caches bypassed',
         'scope':'4 original timing controls, each repeated twice already declared in the first comparison; descriptive local timings, background load uncontrolled; not independent accuracy or fresh VLM.'})
    cache=cache_hashes();budget=summary()['generation_attempts'];rows=[]
    engines=(ocr._load_engine(),front_latin._load(),ingredient_rows._load_recognizer())
    modules['ocr']._engine=engines[0];modules['front_latin']._engine=engines[1];modules['ingredient_rows']._recognizer=engines[2]
    warm=Image.new('RGB',(400,220),'white');ImageDraw.Draw(warm).text((35,90),'EYES TEST 2026',fill='black')
    list(engines[0].predict(np.asarray(warm)[:,:,::-1]))
    for model in engines[1:]:list(model.predict([np.full((48,160,3),255,dtype='uint8')],batch_size=1))
    with ExitStack() as stack:
        stack.enter_context(privacy.retention_scope(False));stack.enter_context(modules['privacy'].retention_scope(False))
        for prefix in ['eyes',package.__name__]:
            for path in ['gemini.request_json','baselines.request_json','pipeline.generate_observation','pipeline.extract_image']:
                stack.enter_context(patch(prefix+'.'+path,side_effect=AssertionError('no model generation')))
        for index,case in enumerate(cases):
            order=['before','after'] if (index+index//4)%2==0 else ['after','before']
            for phase in order:
                current=phase=='after';shop=shopping if current else modules['shopping'];ko=ocr if current else modules['ocr'];en=front_latin if current else modules['front_latin']
                profile=Profile(allergens=['우유','땅콩','밀']) if current else modules['personalization'].Profile(allergens=['우유','땅콩','밀'])
                proxy=EmptyOCRCache(output/'empty_cache'/phase/str(index))
                with patch.object(ko,'LOCAL',proxy),patch.object(en,'LOCAL',proxy):
                    at=datetime.now(timezone.utc).isoformat();cpu=time.process_time();start=time.perf_counter();answer,facts=shop.analyze((ROOT/case['path']).read_bytes(),profile,allow_generation=False);elapsed=time.perf_counter()-start;cpu=time.process_time()-cpu
                row={'name':case['name'],'started_at_utc':at,'ended_at_utc':datetime.now(timezone.utc).isoformat(),'cpu_seconds':round(cpu,4),'phase':phase,'seconds':round(elapsed,4),'id':(facts[-1].get('catalog_record') or {}).get('id'),'source_mode':answer['source_mode']}
                rows.append(row);dump(output/'rows.json',rows);print(json.dumps(row,ensure_ascii=False),flush=True)
    # Repeat the sleep-affected brightness photo without altering its raw record.
    brightness=data[13];proxy=EmptyOCRCache(output/'brightness_empty_cache')
    with privacy.retention_scope(False),patch.object(ocr,'LOCAL',proxy),patch.object(front_latin,'LOCAL',proxy),patch('eyes.pipeline.extract_image',side_effect=AssertionError('no VLM')):
        at=datetime.now(timezone.utc).isoformat();cpu=time.process_time();start=time.perf_counter()
        answer,facts=shopping.analyze((ROOT/brightness['path']).read_bytes(),Profile(allergens=['우유','땅콩','밀']),allow_generation=False)
        repeated={'started_at_utc':at,'ended_at_utc':datetime.now(timezone.utc).isoformat(),'seconds':round(time.perf_counter()-start,4),'cpu_seconds':round(time.process_time()-cpu,4),'matched_id':(facts[-1].get('catalog_record') or {}).get('id'),'expected_id':brightness['expected_id']}
    dump(output/'brightness_retest.json',repeated)
    before=distribution([r['seconds'] for r in rows if r['phase']=='before']);after=distribution([r['seconds'] for r in rows if r['phase']=='after'])
    integrity={'sources_unchanged':hashes=={p.relative_to(ROOT).as_posix():digest(p) for p in sources},'cache_unchanged':cache==cache_hashes(),'new_api_calls':summary()['generation_attempts']-budget}
    result={'before':before,'after':after,'median_reduction_fraction':round(1-after['median_seconds']/before['median_seconds'],4),'rows':rows,'brightness_retest':repeated,'integrity':integrity,
        'scope':'Same predictor objects and same 4 original images twice, alternating order, no OCR cache. Initialization and synthetic warmup excluded. Two observations per image/method; no controlled background load or production SLA.'}
    dump(output/'metrics.json',result);print(json.dumps(result,ensure_ascii=False),flush=True)
    assert all([integrity['sources_unchanged'],integrity['cache_unchanged'],integrity['new_api_calls']==0])

if __name__=='__main__':
    # Temporary system-idle inhibition, reset on exit. Manual lid/sleep still wins.
    kernel=ctypes.windll.kernel32 if os.name=='nt' else None
    if kernel:kernel.SetThreadExecutionState(0x80000001)
    try:main()
    finally:
        if kernel:kernel.SetThreadExecutionState(0x80000000)
