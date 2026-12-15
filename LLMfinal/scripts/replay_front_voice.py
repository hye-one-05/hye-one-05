"""Replay frozen actual OCR traces through the new spoken-copy layer. No OCR/AI."""
import hashlib,json,os,sys
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
os.environ['EYES_OFFLINE_DEMO']='1'
from eyes import shopping,verification
from eyes.personalization import Profile
from eyes.privacy import retention_scope
from eyes.runtime import build_fingerprint
from eyes.budget import summary
from validate_performance import cache_hashes
from verify_current_service import digest,dump,inference_one,compare
from rescore_assistant_visual import validate_review


def main():
    run=ROOT/'experiments/front_refine_v5/comparison_release/after'
    frozen=json.loads((run/'frozen_config.json').read_text(encoding='utf-8'))
    rows=json.loads((run/'front_results.json').read_text(encoding='utf-8'))
    changed=[k.replace('\\','/') for k,v in frozen['source_hashes'].items() if digest(ROOT/k)!=v]
    assert changed==['src/eyes/narration.py'],changed
    out=ROOT/'experiments/front_refine_v5/voice_20261129';cache=cache_hashes();budget=summary()['generation_attempts'];results=[]
    with retention_scope(False),patch('eyes.pipeline.extract_image',side_effect=AssertionError('No VLM/label inference')):
        for case,row in zip(frozen['dataset'],rows):
            assert digest(ROOT/case['path'])==case['image_sha256']
            trace=list(row['trace']);count=0
            def reader(name):
                def read(*a,**kw):
                    nonlocal count
                    step=trace[count];count+=1
                    assert step['step']==name and step['detailed']==kw.get('detailed',False)
                    return {'lines':step['lines'],'cache_hit':False,'attempted':step.get('attempted',False),'engine':'frozen-real-OCR-trace'}
                return read
            with ExitStack() as stack:
                for name in ['read_image','read_front_image','read_front_quantities','read_front_brand_region']:stack.enter_context(patch.object(shopping,name,reader(name)))
                answer,facts=shopping.analyze((ROOT/case['path']).read_bytes(),Profile(allergens=['우유','땅콩','밀'],sugar_limit_g_per_100g=10),allow_generation=False)
            assert count==len(trace)
            actual=(facts[-1].get('catalog_record') or {}).get('id');candidates=[x['id'] for x in answer.get('front_candidates',[])]
            assert actual==row['actual_id'] and candidates==row['candidate_ids']
            if not actual:assert all(a['decision']=='UNKNOWN' for a in answer['allergen_results'])
            results.append({'name':case['name'],'identity_unchanged':True,'id':actual,'candidate_ids':candidates,'speech':answer['speech'],'narration_version':answer.get('narration_version')})
    protocol=verification.protocol();labels=[]
    with retention_scope(False),patch('eyes.gemini.request_json',side_effect=AssertionError('No generation')),patch('eyes.pipeline.generate_observation',side_effect=AssertionError('No generation')):
        for sample in protocol['samples']:labels.append(inference_one(sample,'EYES_DB',Profile(**protocol['profile']),False))
    reference=json.loads((ROOT/'data/annotations/assistant_visual_service_review_v1.json').read_text(encoding='utf-8'))
    label_comparison=compare(labels,validate_review(reference,protocol),protocol['profile'],['EYES_DB'])
    dump(out/'label_predictions.json',labels)
    result={'passed':len(results)==25,'build_id':build_fingerprint(),'cases':len(results),'changed_frozen_sources':changed,'label_comparison':label_comparison,
            'recognition_sources_unchanged':True,'new_api_calls':summary()['generation_attempts']-budget,'cache_unchanged':cache==cache_hashes(),
            'results':results,'scope':'Actual saved OCR traces replayed, same images and unchanged recognition code; verifies copy integration, not fresh OCR inference or new performance measurements.'}
    dump(out/'trace_replay.json',result);assert result['new_api_calls']==0 and result['cache_unchanged'];print(json.dumps({k:v for k,v in result.items() if k!='results'},ensure_ascii=False))


if __name__=='__main__':main()
