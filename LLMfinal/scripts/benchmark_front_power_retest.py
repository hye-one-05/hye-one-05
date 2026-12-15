"""Supplementary retiming of power-interrupted product pairs; original rows preserved.

The test protocol and both code versions are fixed before any test prediction.
Only public photographs and a virtual profile are used. No new model API calls.
"""
from contextlib import ExitStack
import ctypes
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import sys
import time
import types
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
os.environ['EYES_OFFLINE_DEMO']='1'
os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
from eyes import shopping,ocr,front_latin,ingredient_rows,privacy
from eyes.personalization import Profile
from eyes.budget import summary as budget_summary
from validate_performance import EmptyOCRCache,distribution,cache_hashes
from PIL import Image,ImageDraw
import numpy as np


def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.replace(path)


def main():
    root=ROOT/'experiments/front_development_20261201'
    out=root/'power_retest';out.mkdir(parents=True,exist_ok=False)
    old_source=root/'baseline_source/src/eyes'
    package=types.ModuleType('eyes_before_expansion');package.__path__=[str(old_source)]
    sys.modules[package.__name__]=package
    old_config=importlib.import_module(package.__name__+'.config');old_config.ROOT=ROOT;old_config.LOCAL=ROOT/'.local'
    old={name:importlib.import_module(package.__name__+'.'+name)
         for name in ['shopping','ocr','front_latin','ingredient_rows','privacy','personalization']}
    data_root=ROOT/'experiments/front_evaluation_20261201_v2'
    dataset=read(data_root/'dataset.json')
    reviews={x['product_id']:x for x in read(data_root/'assistant_source_pair_review.json')['reviews']}
    audit=read(root/'frozen60_paired/power_audit.json')
    wanted=set(audit['affected_product_ids'])
    cases=[x for x in dataset['cases'] if x['split']=='frozen_evaluation' and x['product_id'] in wanted]
    assert len(cases)==len(wanted) and all(reviews[x['product_id']]['eligible_for_source_paired_probe'] for x in cases)
    for c in cases:assert sha(ROOT/c['path'])==c['image_sha256']
    files=[*(ROOT/'src/eyes').glob('*.py'),*old_source.glob('*.py'),*(ROOT/'data/products').glob('*.json'),Path(__file__)]
    hashes={p.relative_to(ROOT).as_posix():sha(p) for p in files}
    budget_before=budget_summary()['generation_attempts'];cache_before=cache_hashes()
    save(out/'frozen_config.json',{'power_audit_sha256':sha(root/'frozen60_paired/power_audit.json'),'dataset_sha256':sha(data_root/'dataset.json'),
         'reference_sha256':sha(data_root/'assistant_source_pair_review.json'),'source_hashes':hashes,
         'cases':cases,'order':'before/after on even indices, after/before on odd indices; serial, same predictors',
         'observations_per_product_per_method':1,'cache_condition':'all OCR caches bypassed, initialization/warmup excluded',
         'cpu_threads':4,'python':platform.python_version(),'platform':platform.platform(),
         'inference_inputs':'Image bytes and virtual profile only; expected ID/name/reference never passed to analyze.',
         'profile':{'allergens':['우유','땅콩','밀']},'max_new_model_api_calls':0,
         'scope':'Preselected balanced public source-paired photos, assistant-reviewed compatible identities; '
                 'unverified quantities and imperfect family grouping remain. Not independent human gold, '
                 'physical-camera performance, statistically representative prevalence or a VLM benchmark.'})
    initialization={}
    engines=[]
    for name,load in [('korean',ocr._load_engine),('english',front_latin._load),('korean_recognizer',ingredient_rows._load_recognizer)]:
        start=time.perf_counter();engine=load();initialization[name]=round(time.perf_counter()-start,4);engines.append(engine)
    old['ocr']._engine,old['front_latin']._engine,old['ingredient_rows']._recognizer=engines
    warm=Image.new('RGB',(400,220),'white');ImageDraw.Draw(warm).text((40,90),'EYES TEST 2026',fill='black')
    list(engines[0].predict(np.asarray(warm)[:,:,::-1]))
    for engine in engines[1:]:list(engine.predict([np.full((48,160,3),255,dtype='uint8')],batch_size=1))
    save(out/'initialization.json',initialization)
    rows=[]
    with ExitStack() as stack:
        stack.enter_context(privacy.retention_scope(False));stack.enter_context(old['privacy'].retention_scope(False))
        for prefix in ['eyes',package.__name__]:
            for name in ['gemini.request_json','baselines.request_json','pipeline.generate_observation','pipeline.extract_image']:
                stack.enter_context(patch(prefix+'.'+name,side_effect=AssertionError('No model/API generation')))
        for index,case in enumerate(cases):
            for phase in (['before','after'] if index%2==0 else ['after','before']):
                current=phase=='after'
                shop=shopping if current else old['shopping'];ko=ocr if current else old['ocr'];en=front_latin if current else old['front_latin']
                profile=Profile(allergens=['우유','땅콩','밀']) if current else old['personalization'].Profile(allergens=['우유','땅콩','밀'])
                with ExitStack() as local:
                    empty=EmptyOCRCache(out/'empty_cache')
                    local.enter_context(patch.object(ko,'LOCAL',empty));local.enter_context(patch.object(en,'LOCAL',empty))
                    start=time.perf_counter();cpu=time.process_time();at=datetime.now(timezone.utc).isoformat()
                    try:
                        answer,facts=shop.analyze((ROOT/case['path']).read_bytes(),profile,allow_generation=False)
                        found=(facts[-1].get('catalog_record') or {}).get('id')
                        candidates=[x['id'] for x in answer.get('front_candidates',[])]
                        row={'status':'complete','actual_id':found,'candidate_ids':candidates,
                             'source_mode':answer['source_mode'],'source_correct_auto':found==case['product_id'],
                             'source_wrong_auto':bool(found and found!=case['product_id']),
                             'source_expected_candidate_or_auto':found==case['product_id'] or case['product_id'] in candidates,
                             'unconfirmed_positive_claims':sum(a['decision'] in {'CONTAINS','MAY_CONTAIN'} for a in answer['allergen_results']) if not found else 0}
                    except Exception as error:
                        row={'status':'error','error_type':type(error).__name__}
                    row.update(phase=phase,product_id=case['product_id'],name=case['name'],category=case['category'],
                               seconds=round(time.perf_counter()-start,4),cpu_seconds=round(time.process_time()-cpu,4),started_at_utc=at)
                rows.append(row);save(out/'rows.json',rows)
                if len(rows)%4==0 or row['status']=='error':
                    print(json.dumps({'observations':len(rows),'total':len(cases)*2,'phase':phase,'seconds':row['seconds'],'status':row['status']},ensure_ascii=False),flush=True)
    metrics={}
    for phase in ['before','after']:
        chosen=[x for x in rows if x['phase']==phase]
        metrics[phase]={'products':len(chosen),'complete':sum(x['status']=='complete' for x in chosen),
                        'source_correct_auto':sum(x.get('source_correct_auto',False) for x in chosen),
                        'source_wrong_auto':sum(x.get('source_wrong_auto',False) for x in chosen),
                        'source_expected_candidate_or_auto':sum(x.get('source_expected_candidate_or_auto',False) for x in chosen),
                        'unconfirmed_positive_claims':sum(x.get('unconfirmed_positive_claims',0) for x in chosen),
                        'latency_including_errors':distribution([x['seconds'] for x in chosen])}
    integrity={'code_data_unchanged':hashes=={p.relative_to(ROOT).as_posix():sha(p) for p in files},
               'old_cache_unchanged':cache_before==cache_hashes(),'new_model_api_calls':budget_summary()['generation_attempts']-budget_before}
    result={'completed':len(rows)==len(cases)*2,'methods':metrics,'integrity':integrity,
            'scope':'One alternating uncached observation per public photo/method, shared predictors; background load uncontrolled. '
                    'Source-paired provisional expectations, not human-gold/physical-camera/VLM performance.'}
    save(out/'metrics.json',result)
    assert all([integrity['code_data_unchanged'],integrity['old_cache_unchanged'],integrity['new_model_api_calls']==0])
    print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=='__main__':
    kernel=ctypes.windll.kernel32 if os.name=='nt' else None
    if kernel:kernel.SetThreadExecutionState(0x80000001)
    try:main()
    finally:
        if kernel:kernel.SetThreadExecutionState(0x80000000)
