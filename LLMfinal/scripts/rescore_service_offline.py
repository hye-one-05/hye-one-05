"""Re-score fixed answers against saved human reviews; model calls forbidden."""
import argparse,copy,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import verification as v
from eyes.budget import summary
from verify_current_service import score_run,digest,dump,human_reference

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--store',type=Path);args=parser.parse_args()
    if args.store:v.LOCAL=args.store.resolve()
    pointer=json.loads((ROOT/'experiments/service_verification/latest.json').read_text(encoding='utf-8'))
    directory=(ROOT/pointer['directory']).resolve()
    if not directory.is_relative_to((ROOT/'experiments/service_verification').resolve()):raise ValueError('검증 실행 경로가 맞지 않습니다.')
    frozen=json.loads((directory/'frozen_config.json').read_text(encoding='utf-8'))
    snapshot={}
    for row in frozen['protocol']['samples']:
        value=v.current(row['id'])
        if not value or value['image_sha256']!=row['image_sha256']:continue
        v.HumanReview.model_validate({k:value[k] for k in v.HumanReview.model_fields if k in value})
        snapshot[row['id']]=value
    if len(snapshot)!=len(frozen['protocol']['samples']):
        print(json.dumps({'completed':False,'saved_products':len(snapshot),'required_products':len(frozen['protocol']['samples']),'message':'모든 상품의 직접 확인·정답 저장을 마친 뒤 재평가해 주세요.'},ensure_ascii=False));return
    before=summary()['generation_attempts'];predictions=digest(directory/'predictions.jsonl')
    deny=AssertionError('Offline scoring cannot call a model')
    with patch('eyes.gemini.request_json',side_effect=deny),patch('eyes.baselines.request_json',side_effect=deny),patch('eyes.pipeline.extract_image',side_effect=deny),patch.object(v,'current',side_effect=lambda sid:copy.deepcopy(snapshot.get(sid))):
        result=score_run(directory)
    assert digest(directory/'predictions.jsonl')==predictions
    assert summary()['generation_attempts']==before
    scoring=json.loads((directory/'latest_scoring.json').read_text(encoding='utf-8'))['directory']
    private=v.LOCAL/'verification/service_v1/scoring_snapshots'/Path(scoring).name
    dump(private/'human_references.json',snapshot)
    payload={'completed':True,'saved_products':len(snapshot),'primary':result['primary'],
        'assisted_reviews':sum(bool(x.get('assistance_source')) for x in snapshot.values()),
        'independent_test':False,'new_api_calls':0,'predictions_sha256':predictions,'scoring_directory':scoring,
        'excluded_allergen_items':sum(a['decision']=='UNSCORABLE' for x in snapshot.values() for a in x['allergens']),
        'excluded_sugar_items':sum(not human_reference(x)['sugar_scoreable'] for x in snapshot.values())}
    dump(ROOT/'experiments/service_verification/latest_human_evaluation.json',payload)
    print(json.dumps(payload,ensure_ascii=False))

if __name__=='__main__':main()
