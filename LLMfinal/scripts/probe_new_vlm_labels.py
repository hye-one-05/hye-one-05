"""Small frozen VLM/grounding probe, separate from front OCR/DB evaluation.

Inputs deliberately include two low-resolution backs and two images that are
still fronts despite being imgurl2. No image-visible allergen gold is invented.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from eyes import baselines,pipeline,shopping,gemini
from eyes.budget import summary as budget_summary
from eyes.config import MODEL,api_mode
from eyes.personalization import Profile
from eyes.identity import identity_view
from eyes.cache_policy import CacheMissError
from verify_current_service import FreeGate


def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(path)


def protocol():
    source=ROOT/'experiments/front_evaluation_20261201_v2'
    data=read(source/'dataset.json');extra={x['product_id']:x for x in read(source/'label_availability.json')['results']}
    names=[('알찬양파','package_back_small_text'),('포스틱','package_back_small_text'),
           ('커피빈 카페라떼','front_without_ingredient_panel'),('데미소다 자몽','front_multipack_without_ingredient_panel')]
    cases=[]
    for index,(name,kind) in enumerate(names,1):
        product=next(x for x in data['cases'] if x['split']=='new_development' and x['name']==name)
        image=extra[product['product_id']]
        assert image['status']=='available' and sha(ROOT/image['path'])==image['image_sha256']
        cases.append({'id':f'N{index:02d}','source_product_id':product['product_id'],'source_name':name,
                      'path':image['path'],'sha256':image['image_sha256'],'source_url':image['source_url'],
                      'input_kind':kind,'image_visible_allergen_gold':None,'independent_human_reviewed':False})
    return {'version':1,'model':MODEL,'methods':['VLM_ONLY_B1','VLM_OCR_EVIDENCE_NO_DB'],
            'profile':{'allergens':['우유','땅콩','밀']},'temperature':0,'max_output_tokens':4096,
            'selection_before_inference':True,'cases':cases,
            'reference_policy':'No clinical or extraction accuracy score without image-visible verified gold. '
                               'Inspect schema completion, abstention and supported evidence; report raw failures.',
            'input_policy':'Image bytes only for B1, image bytes plus actual OCR for proposed extraction. '
                           'No source names/IDs, DB ingredients, reference notes or expected labels in prompts.',
            'comparison_scope':'Bundled methods, different prompts and profile placement; not an isolated OCR ablation. '
                               'Public archival photos, not real camera or independent human evaluation.'}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--prepare-only',action='store_true')
    parser.add_argument('--allow-free-generation',action='store_true')
    parser.add_argument('--max-new-calls',type=int,default=0)
    args=parser.parse_args()
    if not 0<=args.max_new_calls<=12 or args.max_new_calls and not args.allow_free_generation:
        raise ValueError('Use an explicit bounded Free run, at most 12 physical calls including retries.')
    root=ROOT/'experiments/vlm_label_probe_20261201';root.mkdir(parents=True,exist_ok=True)
    frozen=protocol();path=root/'protocol.json'
    if path.exists():assert read(path)==frozen,'Frozen protocol changed'
    else:save(path,frozen)
    if args.prepare_only:
        print(json.dumps({'prepared':len(frozen['cases']),'methods':frozen['methods'],'new_model_api_calls':0}));return
    out=root/'run_01';out.mkdir(exist_ok=False)
    hashes={p.relative_to(ROOT).as_posix():sha(p) for p in [*(ROOT/'src/eyes').glob('*.py'),*(ROOT/'prompts').glob('*.txt'),path,Path(__file__)]}
    before=budget_summary();gate=FreeGate(args.max_new_calls);rows=[];profile=Profile(**frozen['profile'])
    save(out/'frozen_config.json',{'protocol_sha256':sha(path),'source_hashes':hashes,'api_mode':api_mode(),
         'max_new_calls':gate.limit,'budget_before':before,'started_at_utc':datetime.now(timezone.utc).isoformat()})
    with patch('eyes.baselines.request_json',side_effect=gate.call),patch('eyes.gemini.request_json',side_effect=gate.call):
        for case in frozen['cases']:
            data=(ROOT/case['path']).read_bytes()
            for method in frozen['methods']:
                start=time.perf_counter();calls=gate.attempts
                try:
                    if method=='VLM_ONLY_B1':
                        fact=baselines.run_baseline(data,'B1',profile,max_output_tokens=4096,allow_generation=bool(gate.limit))
                        output=fact['output']
                    else:
                        fact=pipeline.extract_image(data,allow_generation=bool(gate.limit));fact['identity_view']=identity_view(data)
                        output=shopping.describe_facts([fact],profile)
                    row={'status':'complete','output':output,'cache_hit':fact['cache_hit'],
                         'model':fact['model'],'model_version':fact.get('model_version'),
                         'prompt_sha256':fact.get('prompt_sha256'),'usage':fact.get('usage'),
                         'observation':fact.get('observation'),'verified':fact.get('verified'),
                         'ocr':fact.get('ocr'),'raw_response':fact.get('raw_response')}
                except CacheMissError:
                    row={'status':'unavailable_without_generation'}
                except Exception as error:
                    row={'status':'error','error_type':type(error).__name__,'http_status':getattr(error,'status_code',None)}
                row.update(id=case['id'],method=method,wall_seconds=round(time.perf_counter()-start,4),physical_calls=gate.attempts-calls)
                rows.append(row);save(out/'predictions.json',rows)
                print(json.dumps({k:row[k] for k in ['id','method','status','wall_seconds','physical_calls']},ensure_ascii=False),flush=True)
    after=budget_summary()
    result={'cases':len(frozen['cases']),'observations':len(rows),'complete':sum(x['status']=='complete' for x in rows),
            'new_free_physical_calls':gate.attempts,'budget_generation_delta':after['generation_attempts']-before['generation_attempts'],
            'quota_stopped':gate.quota_stopped,'source_unchanged':hashes=={n:sha(ROOT/n) for n in hashes},
            'cache_replays':sum(x.get('cache_hit',False) for x in rows),'gold_accuracy':None,
            'scope':frozen['reference_policy']+' '+frozen['comparison_scope']}
    save(out/'summary.json',result);assert result['source_unchanged']
    print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
