"""Actual local HTTP/OCR/DB smoke check using public photos, never a real account."""
import io
import json
from pathlib import Path
import sys
import time

import httpx
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes.budget import summary


def main():
    launch=json.loads((ROOT/'experiments/laptop_service/launch.json').read_text(encoding='utf-8'))
    base=launch['url'];dataset=json.loads((ROOT/'experiments/front_evaluation_20261201_v2/dataset.json').read_text(encoding='utf-8'))
    case=next(c for c in dataset['cases'] if c['name']=='알찬양파')
    profile={'allergens':['우유','땅콩','밀']};before=summary()['generation_attempts']
    with httpx.Client(base_url=base,timeout=180,headers={'Origin':base}) as client:
        health=client.get('/api/health').raise_for_status().json();assert health['build_id']==launch['build_id']
        start=time.perf_counter()
        response=client.post('/api/analyze',data={'profile':json.dumps(profile)},files={'image':('public-probe.jpg',(ROOT/case['path']).read_bytes(),'image/jpeg')})
        response.raise_for_status();pending=response.json();seconds=time.perf_counter()-start
        assert pending['source_mode']=='capture_request'
        offered=[c['id'] for c in pending['front_candidates']];assert case['product_id'] in offered
        assert all(x['decision']=='UNKNOWN' for x in pending['allergen_results'])
        confirmed=client.post('/api/confirm-product',json={'analysis_id':pending['analysis_id'],'product_id':case['product_id'],'profile':profile}).raise_for_status().json()
        assert confirmed['source_mode']=='catalog' and confirmed['identity_confirmation']=='user_confirmed_front_candidate'
        assert confirmed['product_name']==case['name']
        assert confirmed['needs_additional_image']
        assert '땅콩' not in [x['allergen'] for x in confirmed['allergen_results'] if x['decision'] in ['CONTAINS','MAY_CONTAIN']]
        stream=io.BytesIO();Image.new('RGB',(640,480),'#777777').save(stream,'PNG')
        blank=client.post('/api/analyze',data={'profile':json.dumps(profile)},files={'image':('blank.png',stream.getvalue(),'image/png')}).raise_for_status().json()
        assert blank['source_mode']=='capture_request' and blank.get('capture_quality')=='constant_frame'
        assert all(x['decision']=='UNKNOWN' for x in blank['allergen_results'])
    result={'passed':True,'url':base,'build_id':health['build_id'],'public_front_candidate_ids':offered,
            'auto_confirmed':False,'explicit_known_reference_choice':True,
            'confirmed_decisions':confirmed['allergen_results'],'confirmed_speech':confirmed['speech'],
            'blank_retake':True,'cold_http_seconds':round(seconds,4),
            'new_model_api_calls':summary()['generation_attempts']-before,
            'scope':'Real public photo HTTP/OCR/DB and explicit reference candidate selection in a temporary guest session. '
                    'No real account, physical camera, microphone, independent accuracy or general latency claim.'}
    assert result['new_model_api_calls']==0
    (ROOT/'experiments/front_development_20261201/http_integration.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
