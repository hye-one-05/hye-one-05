"""Replay prior actual OCR observations; never call OCR or a model API."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
os.environ['EYES_OFFLINE_DEMO']='1'
from eyes import shopping,ocr
from eyes.personalization import Profile
from eyes.privacy import retention_scope


def main():
    run=ROOT/'experiments/front_refine_v5/comparison_release/after'
    config=json.loads((run/'frozen_config.json').read_text(encoding='utf-8'))
    rows=json.loads((run/'front_results.json').read_text(encoding='utf-8'))
    results=[]
    for case,row in zip(config['dataset'],rows):
        assert hashlib.sha256((ROOT/case['path']).read_bytes()).hexdigest()==case['image_sha256']
        trace=row['trace'];cursor=0
        def reader(name):
            def call(*args,**kwargs):
                nonlocal cursor
                while cursor<len(trace):
                    step=trace[cursor];cursor+=1
                    if step['step']==name and step.get('detailed',False)==kwargs.get('detailed',False):
                        return {'lines':step['lines'],'cache_hit':False,'attempted':step.get('attempted',False),
                                'engine':'frozen-actual-ocr-trace'}
                raise AssertionError('Requested OCR pass is not covered by the frozen trace: '+name)
            return call
        with ExitStack() as stack:
            stack.enter_context(retention_scope(False))
            for name in ['read_image','read_front_image','read_front_quantities','read_front_brand_region']:
                stack.enter_context(patch.object(shopping,name,reader(name)))
            stack.enter_context(patch('eyes.ocr._load_engine',side_effect=AssertionError('no new OCR')))
            stack.enter_context(patch('eyes.pipeline.extract_image',side_effect=AssertionError('no new VLM')))
            answer,facts=shopping.analyze((ROOT/case['path']).read_bytes(),Profile(allergens=['우유','땅콩','밀']),allow_generation=False)
        actual=(facts[-1].get('catalog_record') or {}).get('id')
        candidates=[x['id'] for x in answer.get('front_candidates',[])]
        expected=case.get('expected_id')
        if not actual:assert all(a['decision']=='UNKNOWN' for a in answer['allergen_results'])
        assert actual==row['actual_id'],case['name']
        if row.get('expected_in_candidates_or_auto'):
            assert actual==expected or expected in candidates,case['name']
        results.append({'name':case['name'],'automatic_id_unchanged':True,'actual_id':actual,
                        'candidate_ids':candidates,'expected_candidate_or_auto':bool(expected and (actual==expected or expected in candidates)),
                        'must_abstain':case.get('must_abstain',False),'unconsumed_prior_passes':len(trace)-cursor})
    result={'passed':True,'cases':len(results),'automatic_ids_unchanged':True,
            'original12_source_expected_candidate_or_auto':sum(x['expected_candidate_or_auto'] for x in results[:12]),
            'new_model_api_calls':0,'new_ocr_calls':0,
            'scope':'Saved actual OCR replay; verifies retrieval regression, not new accuracy or timing.', 'results':results}
    out=ROOT/'experiments/front_development_20261201/prior25_replay.json'
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='results'},ensure_ascii=False))


if __name__=='__main__':main()
