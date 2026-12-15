"""Paired zero-generation front recognition benchmark, preserved before/after code."""
import argparse
import ctypes
from datetime import datetime,timezone
import hashlib
import io
import json
import os
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--phase',choices=['before','after'],required=True)
parser.add_argument('--directory',required=True)
args=parser.parse_args()
directory=(ROOT/args.directory).resolve()
assert directory.is_relative_to((ROOT/'experiments/front_refine_v5').resolve())
target=directory/args.phase;target.mkdir(parents=True,exist_ok=False)
os.environ['EYES_OFFLINE_DEMO']='1'
os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
source=ROOT/'experiments/front_refine_v5/before/source_snapshot/src' if args.phase=='before' else ROOT/'src'
sys.path[:0]=[str(source),str(ROOT/'scripts')]
from eyes import config
# The preserved source tree deliberately has no private models, keys or data.
config.ROOT=ROOT;config.LOCAL=ROOT/'.local'
from eyes import shopping,ocr,front_latin,ingredient_rows,verification,runtime
from eyes.personalization import Profile
from eyes.privacy import retention_scope
from eyes.budget import summary as budget_summary
from verify_current_service import inference_one,compare,dump,digest
from rescore_assistant_visual import validate_review
from validate_performance import distribution,front_case,front_table,cache_hashes,EmptyOCRCache
from PIL import Image

def main():
    dataset=json.loads((ROOT/'experiments/front_auto_v2/dataset.json').read_text(encoding='utf-8'))
    additional=json.loads((ROOT/'experiments/front_speed_v3/additional/dataset.json').read_text(encoding='utf-8'))
    dataset+=additional
    for row in dataset:assert digest(ROOT/row['path'])==row['image_sha256']
    protocol=verification.protocol()
    paths=[*sorted((source/'eyes').glob('*.py')),Path(__file__),ROOT/'app.py',*sorted((ROOT/'data/products').glob('*.json'))]
    frozen={str(p.relative_to(ROOT)):digest(p) for p in paths}
    cache_before=cache_hashes();budget_before=budget_summary()['generation_attempts']
    fresh_controls=[dataset[i]['name'] for i in [0,4,7,9]]
    dump(target/'frozen_config.json',{'phase':args.phase,'module_source':source.relative_to(ROOT).as_posix(),
         'source_hashes':frozen,'dataset':dataset,'same_run_fresh_controls':fresh_controls,
         'mode':'all OCR caches bypassed' if args.phase=='after' else '4 original control cases + 8 added photos uncached; other 13 use preexisting OCR',
         'max_new_api_calls':0,'references_not_used_for_inference':True,
         'reference_scope':'Known development set + deterministically selected same-source new photos, metadata identity references, nonblind AI label review; no independent human gold or physical capture.',
         'budget_before':budget_before,'ocr_threads':4})
    for path in paths:
        relative=path.relative_to(source) if path.is_relative_to(source) else path.relative_to(ROOT)
        out=target/'source_snapshot'/relative;out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(path.read_bytes())
    rows=[];labels=[];initialization={};profile=Profile(allergens=['우유','땅콩','밀'],sugar_limit_g_per_100g=10)
    deny=AssertionError('Zero-generation benchmark: no network inference/reference writes')
    with ExitStack() as stack:
        stack.enter_context(retention_scope(False))
        for name in ['eyes.gemini.request_json','eyes.baselines.request_json','eyes.pipeline.generate_observation','eyes.verification.save_review']:
            stack.enter_context(patch(name,side_effect=deny))
        with patch('eyes.pipeline.extract_image',side_effect=deny):
            stream=io.BytesIO();Image.new('RGB',(640,480),(128,128,128)).save(stream,'JPEG')
            start=time.perf_counter();out,_=shopping.analyze(stream.getvalue(),profile,allow_generation=False)
            blank={'seconds':round(time.perf_counter()-start,4),'source_mode':out['source_mode'],
                   'all_unknown':all(a['decision']=='UNKNOWN' for a in out['allergen_results']),
                   'asks_retake':out['needs_additional_image'],'ocr_loaded':ocr._engine is not None}
            dump(target/'blank_first_call.json',blank);print(args.phase+' blank '+str(blank),flush=True)
            for name,loader in [('korean',ocr._load_engine),('english',front_latin._load),('korean_recognizer',ingredient_rows._load_recognizer)]:
                start=time.perf_counter();loader();initialization[name]=round(time.perf_counter()-start,4)
            for i,case in enumerate(dataset):
                cold=args.phase=='after' or case['name'] in fresh_controls or case['split']=='additional_same_source'
                with ExitStack() as local:
                    if cold:
                        empty=EmptyOCRCache(target/'empty_cache'/str(i))
                        local.enter_context(patch.object(ocr,'LOCAL',empty));local.enter_context(patch.object(front_latin,'LOCAL',empty))
                    trace=[]
                    def wrapper(name,fn):
                        def call(*a,**kw):
                            start=time.perf_counter();value=fn(*a,**kw)
                            trace.append({'step':name,'detailed':kw.get('detailed',False),'seconds':round(time.perf_counter()-start,4),
                                          'cache_hit':value.get('cache_hit'),'recognition_windows':value.get('recognition_windows'),'lines':value.get('lines',[]),'attempted':value.get('attempted')})
                            return value
                        return call
                    for name in ['read_image','read_front_image','read_front_quantities','read_front_brand_region']:
                        if hasattr(shopping,name):local.enter_context(patch.object(shopping,name,wrapper(name,getattr(shopping,name))))
                    at=datetime.now(timezone.utc).isoformat();cpu=time.process_time()
                    row=front_case(case,profile,'empty_cache' if cold else 'preexisting_cache',1);row['trace']=trace;row['started_at_utc']=at;row['ended_at_utc']=datetime.now(timezone.utc).isoformat();row['process_cpu_seconds']=round(time.process_time()-cpu,4)
                rows.append(row);dump(target/'front_results.json',rows)
                print(args.phase+' '+str(i+1)+'/'+str(len(dataset))+' '+row['status']+' '+str(row['seconds'])+'s auto='+str(row.get('correct_auto'))+' wrong='+str(row.get('wrong_auto')),flush=True)
        if args.phase=='after':
            for method in protocol['methods']:
                for sample in protocol['samples']:labels.append(inference_one(sample,method,Profile(**protocol['profile']),False))
                print('labels '+method+' done',flush=True)
            dump(target/'label_predictions.json',labels)
    comparison=None
    if labels:
        reference=json.loads((ROOT/'data/annotations/assistant_visual_service_review_v1.json').read_text(encoding='utf-8'))
        comparison=compare(labels,validate_review(reference,protocol),protocol['profile'],protocol['methods'])
    integrity={'source_unchanged':all(digest(ROOT/k)==v for k,v in frozen.items()),
               'old_cache_unchanged':cache_before==cache_hashes(),
               'new_api_attempts':budget_summary()['generation_attempts']-budget_before,
               'empty_cache_writes':len(list((target/'empty_cache').rglob('*.json')))}
    result={'phase':args.phase,'front_table':front_table(rows),'blank_first_call':blank,'engine_initialization':initialization,
            'fresh_control_latency':distribution([r['seconds'] for r in rows if r['name'] in fresh_controls and r['status']=='complete']),
            'label_comparison':comparison,'integrity':integrity,'cases':len(rows),
            'scope':'Same-source metadata reference and known development photos; no new VLM/physical camera/independent human gold. Timings descriptive, no background-load control.'}
    dump(target/'metrics.json',result)
    print(json.dumps({'phase':args.phase,'integrity':integrity,'table':{s:{k:v[k] for k in ['cases','completed','correct_auto','wrong_auto','expected_in_candidates_or_auto']} for s,v in result['front_table'].items()}},ensure_ascii=False),flush=True)
    assert integrity['source_unchanged'] and integrity['old_cache_unchanged'] and integrity['new_api_attempts']==0 and integrity['empty_cache_writes']==0

if __name__=='__main__':
    kernel=ctypes.windll.kernel32 if os.name=='nt' else None
    if kernel:kernel.SetThreadExecutionState(0x80000001)
    try:main()
    finally:
        if kernel:kernel.SetThreadExecutionState(0x80000000)
