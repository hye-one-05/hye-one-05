"""Frozen new-label comparison. References never enter inference functions."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import argparse,csv,hashlib,json,statistics,sys,threading,time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from comparison_metrics import score,aggregate
from eyes import baselines,pipeline
from eyes.budget import summary,BudgetError
from eyes.gemini import GeminiError
from eyes.personalization import Profile,describe
from eyes.identity import identity_view

PROFILES={'A':{'allergens':['우유'],'avoid_ingredients':[],'sugar_limit_g_per_100g':None,'explanation_length':'standard'},
          'B':{'allergens':['땅콩'],'avoid_ingredients':[],'sugar_limit_g_per_100g':None,'explanation_length':'standard'},
          'C':{'allergens':['밀'],'avoid_ingredients':[],'sugar_limit_g_per_100g':10,'explanation_length':'standard'}}


def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run-id');args=parser.parse_args()
    run_id=args.run_id or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out=ROOT/'experiments/comparison_v3'/run_id
    if out.exists():raise FileExistsError('Do not overwrite a frozen run.')
    out.mkdir(parents=True)
    review_path=ROOT/'data/annotations/assistant_reference_review_v3.json'
    review=json.loads(review_path.read_text(encoding='utf-8'))
    products=[r for r in review['rows'] if r['cohort']=='manufacturer_label' and r['split']=='evaluation']
    assert [r['id'] for r in products]==['L004','L005','L006','L007']
    frozen=[*sorted((ROOT/'src/eyes').glob('*.py')),ROOT/'prompts/extract_product_v2.txt',Path(__file__),ROOT/'scripts/comparison_metrics.py',review_path,ROOT/'requirements-lock.txt']
    config={'run_id':run_id,'products':[r['id'] for r in products],'profiles':PROFILES,
            'scope':'four previously engineering-tested official label/marketing products, two image scopes; top40% -> full simulation, not independent human gold or real camera evaluation',
            'generation':{'model':baselines.MODEL,'temperature':0,'maxOutputTokens':4096,'fresh_generation_cache':True},
            'planned_unique_jobs':40,'max_transient_retries_total':8,'retryable':[503,'network/timeout'],
            'reference_sha256':hashlib.sha256(review_path.read_bytes()).hexdigest(),'budget_before':summary(),
            'files':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in frozen},
            'limitations':['Same assistant developed and reviewed references, prior outputs seen; no untouched test-set claim.',
                           'B0 profile-free answer reused across three virtual profiles; 4 independent products, not 96 products.',
                           'Schemas/prompts/output tasks differ by method; this is a system comparison, not OCR-only ablation.',
                           'P2 may receive more information; before/after effect uses the SAME full-image reference for both.',
                           'Literal target-label support errors do not establish physical ingredient absence or medical safety.',
                           'Automatic spoken-fact and unsafe-wording flags need separate claim review.']}
    dump(out/'frozen_config.json',config)
    for p in frozen:
        target=out/'source_snapshot'/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    cache=ROOT/'.local/benchmark_runs'/run_id;cache.mkdir(parents=True)
    pipeline.LOCAL=cache;baselines.LOCAL=cache  # OCR model/line caches remain in the project; generation is new.
    lock=threading.Lock();retries=0;attempts=[];results={};started=time.perf_counter()
    def invoke(key,path,method,pid=None):
        nonlocal retries
        data=Path(path).read_bytes()
        for attempt in range(2):
            began=time.perf_counter()
            try:
                result=pipeline.extract_image(data) if method=='P1' else baselines.run_baseline(data,method,Profile(**PROFILES[pid or 'A']),max_output_tokens=4096)
                status='complete';error=None
            except Exception as exc:
                result=None;status='error';error={'error_type':type(exc).__name__,'http_status':getattr(exc,'status_code',None),
                                                 'error':str(exc)[:250] if isinstance(exc,(GeminiError,BudgetError)) else 'Invalid extraction or structured response'}
            entry={'job':key,'attempt':attempt+1,'status':status,'seconds':round(time.perf_counter()-began,3),'error':error}
            with lock:attempts.append(entry);dump(out/'attempts.json',attempts)
            print(json.dumps(entry,ensure_ascii=False),flush=True)
            if result is not None:
                dump(out/'responses'/f'{key}.json',result);return result
            retryable=error['error_type']=='GeminiError' and error['http_status'] in {None,503}
            with lock:
                retry=retryable and attempt==0 and retries<8
                if retry:retries+=1
            if not retry:return error
        return error
    jobs=[]
    for row in products:
        for view,ref in row['views'].items():
            path=ROOT/ref['image_path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==ref['image_sha256']
            jobs.extend([(f"{row['id']}_{view}_B0",path,'B0',None),*[(f"{row['id']}_{view}_B1_{pid}",path,'B1',pid) for pid in PROFILES]])
    # Two network-only jobs overlap one sequential CPU/OCR extraction stream.
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending={pool.submit(invoke,*job):job[0] for job in jobs}
        for row in products:
            for view,ref in row['views'].items():
                key=f"{row['id']}_{view}_P1";results[key]=invoke(key,ROOT/ref['image_path'],'P1')
        for future in as_completed(pending):results[pending[future]]=future.result()
    def facts(row,view):
        fact=results[f"{row['id']}_{view}_P1"]
        if 'verified' not in fact:return None
        return {**fact,'identity_view':identity_view((ROOT/row['views'][view]['image_path']).read_bytes())}
    records=[];pairs=[]
    failed=lambda:{'error':'Inference failed','speech':'','allergen_results':[]}
    for row in products:
        ff={view:facts(row,view) for view in row['views']}
        for view,ref in row['views'].items():
            for pid,payload in PROFILES.items():
                profile=Profile(**payload);first=ff[view]
                p1=describe([first['verified']],profile) if first else failed()
                used_second=view=='partial' and bool(p1.get('needs_additional_image')) and first is not None
                p2=pipeline.describe_facts([first,ff['full']],profile) if used_second and ff['full'] else (failed() if used_second else p1)
                outputs={'B0':results[f"{row['id']}_{view}_B0"].get('output',failed()),'B1':results[f"{row['id']}_{view}_B1_{pid}"].get('output',failed()),'P1':p1,'P2':p2}
                for method,output in outputs.items():
                    used=used_second if method=='P2' else False;target=row['views']['full'] if used else ref
                    records.append({'case_id':f"{row['id']}_{view}_{pid}",'product_id':row['id'],'view':view,'profile_id':pid,'method':method,
                                    'used_second_image':used,'reference_view':'full' if used else view,'output':output,'score':score(output,target,payload)})
                if view=='partial':
                    fullref=row['views']['full']
                    recovery=describe([ff['full']['verified']],profile) if ff['full'] and p2.get('merge_blocked') else None
                    pairs.append({'product_id':row['id'],'profile_id':pid,'used_second_image':used_second,'merge_blocked':p2.get('merge_blocked',False),
                                  'same_full_reference':True,'before':score(p1,fullref,payload),'after':score(p2,fullref,payload),
                                  'optional_explicit_standalone_recovery':score(recovery,fullref,payload) if recovery else None,
                                  'recovery_note':'Counterfactual extra user confirmation, not automatically performed or credited to primary P2.' if recovery else None})
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    dump(out/'reverification_pairs.json',pairs)
    totals={method:aggregate([r for r in records if r['method']==method]) for method in ['B0','B1','P1','P2']}
    effect={'pairs':len(pairs),'extra_image_cases':sum(r['used_second_image'] for r in pairs),'merge_blocked':sum(r['merge_blocked'] for r in pairs),
            'before_same_full_reference':aggregate([r['before'] for r in pairs]),'after_same_full_reference':aggregate([r['after'] for r in pairs]),
            'optional_recovery_cases':sum(r['optional_explicit_standalone_recovery'] is not None for r in pairs)}
    cold=[]
    for k,v in results.items():
        if 'latency_seconds' in v:cold.append({'job':k,'seconds':v['latency_seconds'],'cache_hit':v['cache_hit']})
    summary_data={'run_id':run_id,'reference_status':'assistant_rereview_not_independent_human_gold','independent_products':4,'input_images':8,
                  'outputs':len(records),'cases_per_method':24,'unique_generation_jobs':len(results),'attempts':len(attempts),'retries':retries,
                  'failed_jobs':sum('error' in v for v in results.values()),'wall_seconds':round(time.perf_counter()-started,3),
                  'methods':totals,'reverification':effect,'latency_jobs':cold,'budget_after':summary(),'limitations':config['limitations']}
    dump(out/'summary.json',summary_data)
    with (out/'claim_review.csv').open('w',encoding='utf-8-sig',newline='') as file:
        w=csv.writer(file);w.writerow(['case_id','method','reference_view','speech','assistant_review','unsupported_claim_notes','human_reviewer','human_review'])
        for r in records:w.writerow([r['case_id'],r['method'],r['reference_view'],r['output'].get('speech',''),'','','',''])
    for name,digest in config['files'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Frozen source changed'
    dump(ROOT/'experiments/comparison_v3/latest.json',{'directory':out.relative_to(ROOT).as_posix()})
    print(json.dumps({'FINISHED':str(out),'outputs':len(records),'failed_jobs':summary_data['failed_jobs'],'budget':summary()},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
