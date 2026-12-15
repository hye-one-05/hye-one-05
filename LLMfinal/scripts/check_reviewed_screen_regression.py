"""Current rules on historical cached observations; forbid fresh VLM generation."""
from datetime import datetime,timezone
import hashlib,json,sys
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from compare_latest import PROFILES,dump
from comparison_metrics import score,aggregate
from eyes.pipeline import extract_image,describe_facts
from eyes.personalization import Profile,describe
from eyes.identity import identity_view


def main():
    review_path=ROOT/'data/annotations/assistant_reference_review_v3.json'
    review=json.loads(review_path.read_text(encoding='utf-8'))
    products=[r for r in review['rows'] if r['cohort']=='official_screen' and r['split']=='evaluation']
    out=ROOT/'experiments/screen_regression_v3'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    records=[];pairs=[];provenance=[]
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('Historical cache regression cannot call VLM')):
        for row in products:
            facts={}
            for view,ref in row['views'].items():
                data=(ROOT/ref['image_path']).read_bytes()
                assert hashlib.sha256(data).hexdigest()==ref['image_sha256']
                fact=extract_image(data);assert fact['cache_hit']
                facts[view]={**fact,'identity_view':identity_view(data)}
                provenance.append({'product':row['id'],'view':view,'cache_hit':True,'model':fact.get('model'),
                                   'model_version':fact.get('model_version'),'old_generation_reused':True})
            for pid,payload in PROFILES.items():
                profile=Profile(**payload)
                for view,ref in row['views'].items():
                    p1=describe([facts[view]['verified']],profile)
                    used=view=='partial' and p1['needs_additional_image']
                    p2=describe_facts([facts['partial'],facts['full']],profile) if used else p1
                    for method,output in [('P1',p1),('P2',p2)]:
                        target=row['views']['full'] if method=='P2' and used else ref
                        records.append({'case_id':f"{row['id']}_{view}_{pid}",'method':method,'product':row['id'],
                                        'view':view,'profile':pid,'used_second_image':used if method=='P2' else False,
                                        'output':output,'score':score(output,target,payload)})
                    if view=='partial':
                        ref=row['views']['full'];pairs.append({'product':row['id'],'profile':pid,'used_second_image':used,
                            'merge_blocked':p2.get('merge_blocked',False),'before':score(p1,ref,payload),'after':score(p2,ref,payload)})
            print(row['id'],'cached checks saved',flush=True)
            dump(out/'progress.json',{'products_completed':len(provenance)//2,'outputs':len(records)})
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    dump(out/'reverification_pairs.json',pairs)
    summary={'scope':'current deterministic policy on historical VLM observations; supplemental regression only, not a fresh-generation baseline comparison',
             'reference_status':'assistant_rereview_not_human_gold','reference_sha256':hashlib.sha256(review_path.read_bytes()).hexdigest(),
             'independent_products':len(products),'outputs':len(records),'new_vlm_calls':0,
             'provenance':provenance,'methods':{m:aggregate([r for r in records if r['method']==m]) for m in ['P1','P2']},
             'pairs':len(pairs),'merge_blocked':sum(r['merge_blocked'] for r in pairs),
             'before_same_full_reference':aggregate([r['before'] for r in pairs]),
             'after_same_full_reference':aggregate([r['after'] for r in pairs])}
    dump(out/'summary.json',summary);dump(ROOT/'experiments/screen_regression_v3/latest.json',{'directory':out.relative_to(ROOT).as_posix()})
    print(json.dumps({k:summary[k] for k in ['outputs','new_vlm_calls','merge_blocked']},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
