"""Actual cached-image service API regression, without model calls or accounts."""
import json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'src'),str(ROOT/'scripts')]
from fastapi.testclient import TestClient
from app import app
from eyes.budget import summary
from verify_current_service import dump


def main():
    before=summary()['generation_attempts'];checks=[];deny=AssertionError('No model requests during API regression')
    protocol=json.loads((ROOT/'data/manifests/service_verification_v1.json').read_text(encoding='utf-8'))
    with patch('eyes.gemini.request_json',side_effect=deny),patch('eyes.baselines.request_json',side_effect=deny),patch('eyes.pipeline.generate_observation',side_effect=deny),TestClient(app) as client:
        for sid,expected in [('S005',{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'UNKNOWN'}),('L003',{'우유':'CONTAINS','땅콩':'MAY_CONTAIN','밀':'MAY_CONTAIN'})]:
            sample=next(x for x in protocol['samples'] if x['id']==sid);path=ROOT/sample['image_path']
            result=client.post('/api/analyze',files={'image':(path.name,path.read_bytes(),'image/png' if path.suffix=='.png' else 'image/jpeg')},
                data={'profile':json.dumps({'allergens':['우유','땅콩','밀']},ensure_ascii=False)})
            assert result.status_code==200,(sid,result.status_code)
            body=result.json();assert body['cache_hit']
            assert {x['allergen']:x['decision'] for x in body['allergen_results']}==expected
            if sid=='S005':assert '공통으로' in body['speech'] and body['needs_additional_image']
            else:assert any('땅콩' in x['text'] for x in body['label_check']['ocr_lines'])
            checks.append({'id':sid,'allergens':expected,'speech':body['speech'],'source_mode':body['source_mode'],'cache_hit':True})
        shown=client.get('/api/verification/ai-evaluation').json()
        assert shown['methods']['EYES_DB']['known_positive_recalled']==18 and shown['cached_response_reprocessing']
    assert summary()['generation_attempts']==before
    pointer=json.loads((ROOT/'experiments/allergen_recovery_v1/latest.json').read_text(encoding='utf-8'))
    dump(ROOT/pointer['directory']/'api_checks.json',{'checks':checks,'new_model_calls':0,'scope':'Real cached public images through ASGI upload API and virtual profile, no account writes, physical camera or spoken-audio validation.'})
    print(json.dumps({'api_cases':len(checks),'latest_comparison_shown':True,'new_model_calls':0}))


if __name__=='__main__':main()
