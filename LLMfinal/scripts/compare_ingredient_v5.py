"""Repeated benchmark: fixed v4 labels/baselines, new proposed extraction."""
from datetime import datetime,timezone
import csv,hashlib,importlib,json,sys,threading,time,types
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import pipeline
from eyes.personalization import Profile,describe
from eyes.identity import identity_view
from eyes.gemini import GeminiError
from eyes.budget import summary
from rescore_adjudicated import scoped_score
from comparison_metrics import aggregate
from compare_latest import PROFILES,dump


def main():
    prior=ROOT/'experiments/comparison_v3/20261120T170318Z'
    before_path=prior/'adjudicated_analysis/predictions_rescored.jsonl'
    old_rows=[json.loads(s) for s in before_path.read_text(encoding='utf-8').splitlines()]
    reference=ROOT/'data/annotations/assistant_reference_adjudication_v4.json'
    products=[r for r in json.loads(reference.read_text(encoding='utf-8'))['rows'] if r['id'] in ['L004','L005','L006','L007']]
    development=sorted((ROOT/'experiments/ingredient_v5/development').glob('*/checks.json'))[-1]
    checks=json.loads(development.read_text(encoding='utf-8'))['results']
    assert len(checks)==4 and all(r['matches'] for r in checks),'Development cases must pass before freezing benchmark.'
    run_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out=ROOT/'experiments/ingredient_v5/comparison'/run_id;out.mkdir(parents=True)
    development_hashes=json.loads((development.parent/'source_hashes.json').read_text(encoding='utf-8'))
    for name,digest in development_hashes.items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Development source changed before benchmark'
    frozen=[*sorted((ROOT/'src/eyes').glob('*.py')),*sorted((ROOT/'web').glob('*')),*sorted((ROOT/'tests').glob('*.py')),ROOT/'app.py',ROOT/'prompts/extract_product_v2.txt',reference,Path(__file__),ROOT/'scripts/comparison_metrics.py',ROOT/'scripts/rescore_adjudicated.py']
    config={'run_id':run_id,'system_revision':'ingredient-v5.1-conservative-fields','scope':'known benchmark repeated after observed errors; no new independent or untouched test-set claim',
            'profiles':PROFILES,'products':[r['id'] for r in products],'reference_sha256':hashlib.sha256(reference.read_bytes()).hexdigest(),
            'prior_predictions_sha256':hashlib.sha256(before_path.read_bytes()).hexdigest(),
            'baseline_control':'B0/B1 exact successful responses reused unchanged from prior run, not newly generated',
            'proposed_generation':'eight new image extractions with changed prompt/schema; API model ID/temperature0/cap4096 unchanged',
            'max_initial_requests':8,'max_transient_retries_total':2,'retryable':[503,'timeout/network'],'budget_before':summary(),
            'development_log':development.relative_to(ROOT).as_posix(),
            'files':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in frozen}}
    dump(out/'frozen_config.json',config)
    for p in frozen:
        target=out/'source_snapshot'/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    pipeline.LOCAL=ROOT/'.local/ingredient_v5_benchmark'/run_id
    observations={};attempts=[];retries=0
    for row in products:
        for view,ref in row['views'].items():
            data=(ROOT/ref['image_path']).read_bytes();assert hashlib.sha256(data).hexdigest()==ref['image_sha256']
            key=f"{row['id']}_{view}"
            for number in range(2):
                start=time.perf_counter()
                try:
                    fact=pipeline.extract_image(data);observations[key]=fact;dump(out/'responses'/f'{key}.json',fact)
                    attempt={'key':key,'attempt':number+1,'status':'complete','seconds':round(time.perf_counter()-start,3)}
                except Exception as error:
                    attempt={'key':key,'attempt':number+1,'status':'error','error_type':type(error).__name__,'http_status':getattr(error,'status_code',None),'seconds':round(time.perf_counter()-start,3)}
                attempts.append(attempt);dump(out/'attempts.json',attempts);print(json.dumps(attempt),flush=True)
                if attempt['status']=='complete':break
                if attempt['error_type']=='GeminiError' and attempt['http_status'] in {None,503} and number==0 and retries<2:retries+=1;time.sleep(2);continue
                break
    rows=[];pairs=[]
    failure=lambda:{'error':'Proposed extraction failed','speech':'','allergen_results':[]}
    for row in products:
        facts={}
        for view,ref in row['views'].items():
            raw=observations.get(f"{row['id']}_{view}")
            facts[view]={**raw,'identity_view':identity_view((ROOT/ref['image_path']).read_bytes())} if raw else None
        for view,ref in row['views'].items():
            for pid,payload in PROFILES.items():
                profile=Profile(**payload);p1=describe([facts[view]['verified']],profile) if facts[view] else failure()
                used=view=='partial' and bool(p1.get('needs_additional_image')) and facts[view] is not None
                p2=pipeline.describe_facts([facts[view],facts['full']],profile) if used and facts['full'] else (failure() if used else p1)
                for method in ['B0','B1','P1','P2']:
                    old=next(r for r in old_rows if r['case_id']==f"{row['id']}_{view}_{pid}" and r['method']==method)
                    output=old['output'] if method in ['B0','B1'] else p1 if method=='P1' else p2
                    target=row['views']['full'] if method=='P2' and used else ref
                    score=scoped_score(output,target,payload)
                    rows.append({'case_id':old['case_id'],'product_id':row['id'],'view':view,'profile_id':pid,'method':method,
                                 'reference_view':'full' if method=='P2' and used else view,'used_second_image':used if method=='P2' else False,
                                 'baseline_response_reused':method in ['B0','B1'],'output':output,'score':score,'old_score':old['score']})
                if view=='partial':pairs.append({'product_id':row['id'],'profile_id':pid,'merge_blocked':p2.get('merge_blocked',False),
                                                'before':scoped_score(p1,row['views']['full'],payload),'after':scoped_score(p2,row['views']['full'],payload)})
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    dump(out/'reverification_pairs.json',pairs)
    tables={v:{m:aggregate([r for r in rows if r['method']==m and (v=='all' or r['view']==v)]) for m in ['B0','B1','P1','P2']} for v in ['all','full','partial']}
    old_tables={v:{m:aggregate([r for r in old_rows if r['method']==m and (v=='all' or r['view']==v)]) for m in ['B0','B1','P1','P2']} for v in ['all','full','partial']}
    # Same old VLM/OCR observations, no new generation or zoom: isolate rule effects.
    historical={}
    for part in ['responses','availability_recovery/responses','quota_followup/responses']:
        for p in (prior/part).glob('*_P1.json'):historical[p.stem]=json.loads(p.read_text(encoding='utf-8'))
    same_observation=[]
    for row in products:
        for view,ref in row['views'].items():
            old=historical[f"{row['id']}_{view}_P1"]
            verified=pipeline.check_observation(old['observation'],old['ocr'],old['image_id'])
            for pid,payload in PROFILES.items():
                output=describe([verified],Profile(**payload));same_observation.append({'case_id':f"{row['id']}_{view}_{pid}",'view':view,'score':scoped_score(output,ref,payload),'output':output})
    dump(out/'same_observation_rule_only.json',same_observation)
    result={'scope':config['scope'],'independent_products':4,'new_extractions':len(observations),'attempts':len(attempts),'failed_extractions':8-len(observations),
            'outputs':len(rows),'tables':tables,'old_tables':old_tables,'same_old_observations_new_rules':aggregate(same_observation),
            'same_old_observations_new_rules_by_view':{v:aggregate([r for r in same_observation if r['view']==v]) for v in ['full','partial']},
            'paired_before_same_full_reference':aggregate([r['before'] for r in pairs]),'paired_after_same_full_reference':aggregate([r['after'] for r in pairs]),
            'merge_blocked':sum(r['merge_blocked'] for r in pairs),'budget_after':summary()}
    dump(out/'summary.json',result)
    with (out/'metrics.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['version','scope','method',*tables['full']['P1']];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for version,table in [('old',old_tables),('v5',tables)]:
            for scope,methods in table.items():
                for method,values in methods.items():w.writerow({'version':version,'scope':scope,'method':method,**values})
    for name,digest in config['files'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Source changed during frozen evaluation'
    dump(ROOT/'experiments/ingredient_v5/latest.json',{'directory':out.relative_to(ROOT).as_posix()})
    print(json.dumps({'FINISHED':str(out),'new_extractions':len(observations),'failed':result['failed_extractions'],'budget':summary()},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
