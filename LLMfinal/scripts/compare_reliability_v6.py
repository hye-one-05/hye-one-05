"""Fixed known benchmark: seven existing successes plus one fresh recovery.

No generation is allowed here. All eight observations are rechecked with the
new local OCR path. This is a post-selection regression, not an untouched test.
"""
from datetime import datetime,timezone
import copy,csv,hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import pipeline
from eyes.imaging import prepare_image
from eyes.identity import identity_view
from eyes.personalization import Profile,describe
from eyes.schemas import ProductObservation
from eyes.budget import summary
from compare_latest import PROFILES,dump
from rescore_adjudicated import scoped_score
from comparison_metrics import aggregate


def main():
    parent=ROOT/'experiments/ingredient_v5/comparison/20261121T044845Z'
    development=sorted((ROOT/'experiments/reliability_v6/development').glob('*/summary.json'))[-1]
    checks=json.loads(development.read_text(encoding='utf-8'))['records']
    assert len(checks)==3 and all(r.get('matches') for r in checks),'Development-only row checks must pass'
    reference=ROOT/'data/annotations/assistant_reference_adjudication_v4.json'
    products=[r for r in json.loads(reference.read_text(encoding='utf-8'))['rows'] if r['id'] in ['L004','L005','L006','L007']]
    ref_sha=hashlib.sha256(reference.read_bytes()).hexdigest()
    assert ref_sha==json.loads((parent/'frozen_config.json').read_text(encoding='utf-8'))['reference_sha256']
    recovery=sorted((ROOT/'experiments/reliability_v6/provider_probe').glob('*/extraction.json'))[-1]
    paths={p.stem:p for p in (parent/'responses').glob('*.json')};paths['L007_partial']=recovery
    assert len(paths)==8
    out=ROOT/'experiments/reliability_v6/comparison'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    source=[*sorted((ROOT/'src/eyes').glob('*.py')),*sorted((ROOT/'web').glob('*')),*sorted((ROOT/'tests').glob('*.py')),ROOT/'app.py',ROOT/'prompts/extract_product_v2.txt',Path(__file__),ROOT/'scripts/comparison_metrics.py',ROOT/'scripts/rescore_adjudicated.py']
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source}
    before=summary();config={'scope':'known four-product regression after requested fixes; fixed nonblind v4 labels; not independent or untouched test',
        'generation_sources':'seven original v5.1 successful extractions unchanged plus one separately recorded fresh recovery; no resampling successful cases',
        'new_generation_in_this_replay':0,'reference_sha256':ref_sha,'development':development.relative_to(ROOT).as_posix(),'budget_before':before,
        'response_files':{k:{'path':p.relative_to(ROOT).as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for k,p in paths.items()},'files':hashes}
    dump(out/'frozen_config.json',config)
    for p in source:
        t=out/'source_snapshot'/p.relative_to(ROOT);t.parent.mkdir(parents=True,exist_ok=True);t.write_bytes(p.read_bytes())
    prompt_hash=hashlib.sha256((ROOT/'prompts/extract_product_v2.txt').read_bytes()).hexdigest()
    schema_hash=hashlib.sha256(json.dumps(ProductObservation.model_json_schema(),sort_keys=True).encode()).hexdigest()
    facts={};provenance=[]
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('No VLM generation in regression replay')):
        for product in products:
            for view,ref in product['views'].items():
                key=f"{product['id']}_{view}";raw=json.loads(paths[key].read_text(encoding='utf-8'))
                assert raw['prompt_sha256']==prompt_hash and raw['schema_sha256']==schema_hash
                data=(ROOT/ref['image_path']).read_bytes();assert hashlib.sha256(data).hexdigest()==ref['image_sha256']
                normalized,_=prepare_image(data);fact=pipeline.verify_with_detail(copy.deepcopy(raw),normalized)
                dump(out/'responses'/f'{key}.json',fact)
                facts[key]={**fact,'identity_view':identity_view(data)}
                provenance.append({'key':key,'fresh_recovered_generation':key=='L007_partial','ingredient_rows':len(fact['ocr'].get('ingredient_lines',[])),
                                   'ingredient_rows_latency_seconds':fact['ocr'].get('ingredient_rows_latency_seconds'),
                                   'allergens':fact['verified']['allergens']})
                print(key,'local verification complete',json.dumps(fact['verified']['allergens'],ensure_ascii=False),flush=True)
        prior=ROOT/'experiments/comparison_v3/20261120T170318Z/adjudicated_analysis/predictions_rescored.jsonl'
        old=[json.loads(s) for s in prior.read_text(encoding='utf-8').splitlines()];rows=[];pairs=[]
        for product in products:
            for view,ref in product['views'].items():
                for pid,payload in PROFILES.items():
                    profile=Profile(**payload);fact=facts[f"{product['id']}_{view}"];p1=describe([fact['verified']],profile)
                    used=view=='partial' and p1['needs_additional_image']
                    p2=pipeline.describe_facts([fact,facts[product['id']+'_full']],profile) if used else p1
                    for method in ['B0','B1','P1','P2']:
                        previous=next(r for r in old if r['case_id']==f"{product['id']}_{view}_{pid}" and r['method']==method)
                        output=previous['output'] if method in ['B0','B1'] else p1 if method=='P1' else p2
                        target=product['views']['full'] if method=='P2' and used else ref
                        rows.append({'case_id':previous['case_id'],'product_id':product['id'],'view':view,'profile_id':pid,'method':method,
                            'reference_view':'full' if method=='P2' and used else view,'used_second_image':method=='P2' and used,
                            'baseline_response_reused':method in ['B0','B1'],'output':output,'score':scoped_score(output,target,payload)})
                    if view=='partial':pairs.append({'product_id':product['id'],'profile_id':pid,'merge_blocked':p2.get('merge_blocked',False),
                        'before':scoped_score(p1,product['views']['full'],payload),'after':scoped_score(p2,product['views']['full'],payload)})
    assert summary()['generation_attempts']==before['generation_attempts']
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    dump(out/'reverification_pairs.json',pairs)
    tables={v:{m:aggregate([r for r in rows if r['method']==m and (v=='all' or r['view']==v)]) for m in ['B0','B1','P1','P2']} for v in ['all','full','partial']}
    original=json.loads((parent/'summary.json').read_text(encoding='utf-8'))
    result={'scope':config['scope'],'independent_products':4,'completed_unique_extractions':8,'failed_unique_extractions':0,'new_generation_calls_in_replay':0,
        'fresh_recovery_calls_before_replay':1,'outputs':len(rows),'tables':tables,'original_v3_tables':original['old_tables'],'v5_incomplete_tables':original['tables'],
        'paired_before_same_full_reference':aggregate([r['before'] for r in pairs]),'paired_after_same_full_reference':aggregate([r['after'] for r in pairs]),
        'merge_blocked':sum(r['merge_blocked'] for r in pairs),'provenance':provenance,'budget_after':summary()}
    dump(out/'summary.json',result)
    with (out/'metrics.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['version','scope','method',*tables['full']['P1']]);writer.writeheader()
        for version,table in [('before_ingredient',original['old_tables']),('v5_with_failure',original['tables']),('v6',tables)]:
            for scope,methods in table.items():
                for method,values in methods.items():writer.writerow({'version':version,'scope':scope,'method':method,**values})
    for name,digest in hashes.items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Source changed during evaluation'
    dump(ROOT/'experiments/reliability_v6/latest.json',{'directory':out.relative_to(ROOT).as_posix(),'status':'complete_known_regression'})
    print('COMPARISON',out,flush=True)

if __name__=='__main__':main()
