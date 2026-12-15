"""One bounded secondary availability recovery; preserve the primary experiment."""
from datetime import datetime,timezone
import argparse,hashlib,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from compare_latest import PROFILES,dump
from comparison_metrics import score,aggregate
from eyes import baselines,pipeline
from eyes.budget import summary
from eyes.gemini import GeminiError
from eyes.personalization import Profile,describe
from eyes.identity import identity_view


def main():
    p=argparse.ArgumentParser();p.add_argument('directory');p.add_argument('--quota-followup',action='store_true');args=p.parse_args();primary=(ROOT/args.directory).resolve()
    assert primary.is_relative_to(ROOT/'experiments/comparison_v3')
    assert (primary/'summary.json').exists(),'Primary must finish first'
    config=json.loads((primary/'frozen_config.json').read_text(encoding='utf-8'))
    for name,digest in config['files'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
    out=primary/('quota_followup' if args.quota_followup else 'availability_recovery')
    if out.exists():raise FileExistsError('Recovery is one bounded round, not a repeat-until-success loop.')
    out.mkdir()
    review=json.loads((ROOT/'data/annotations/assistant_reference_review_v3.json').read_text(encoding='utf-8'))
    products=[r for r in review['rows'] if r['id'] in config['products']]
    results={p.stem:json.loads(p.read_text(encoding='utf-8')) for p in (primary/'responses').glob('*.json')}
    inherited=set()
    if args.quota_followup:
        earlier=primary/'availability_recovery'
        completed=json.loads((earlier/'summary.json').read_text(encoding='utf-8'))
        assert completed['recovered_jobs'],'Need evidence that generation resumed before reconsidering a quota failure.'
        for p in (earlier/'responses').glob('*.json'):results[p.stem]=json.loads(p.read_text(encoding='utf-8'));inherited.add(p.stem)
    last={}
    for a in json.loads((primary/'attempts.json').read_text(encoding='utf-8')):last[a['job']]=a
    statuses={429} if args.quota_followup else {None,503}
    eligible=sorted(k for k,a in last.items() if k not in results and a['status']=='error' and a['error']['error_type']=='GeminiError' and a['error']['http_status'] in statuses)[:(1 if args.quota_followup else 8)]
    pipeline.LOCAL=ROOT/'.local/benchmark_recovery'/primary.name;baselines.LOCAL=pipeline.LOCAL
    frozen={'scope':('tertiary one-job quota-window check after other generations resumed; primary and secondary remain unchanged' if args.quota_followup else 'secondary availability recovery, not original primary results'),'eligible':eligible,'per_job_attempts':1,
            'stop_round_on_quota_429':True,
            'budget_before':summary(),'protocol':json.loads((ROOT/'data/annotations/availability_recovery_protocol_v3.json').read_text(encoding='utf-8')),
            'files':config['files'],'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    dump(out/'config.json',frozen);dump(out/'source_snapshot.json',{'script':Path(__file__).read_text(encoding='utf-8')});attempts=[];recovered=set()
    for key in eligible:
        # Primary timestamps are measured durations only; filesystem completion is
        # conservatively used as the cooldown origin for this secondary round.
        remaining=60-(time.time()-(primary/'summary.json').stat().st_mtime)
        if remaining>0:raise RuntimeError('Recovery cooldown not complete; wait with other work, then rerun before any requests.')
        ident,view,method,*pid=key.split('_');row=next(r for r in products if r['id']==ident);data=(ROOT/row['views'][view]['image_path']).read_bytes();start=time.perf_counter()
        try:
            response=pipeline.extract_image(data) if method=='P1' else baselines.run_baseline(data,method,Profile(**PROFILES[pid[0] if pid else 'A']),4096)
            results[key]=response;recovered.add(key);dump(out/'responses'/f'{key}.json',response)
            record={'job':key,'status':'complete','seconds':round(time.perf_counter()-start,3)}
        except Exception as error:record={'job':key,'status':'error','error_type':type(error).__name__,'http_status':getattr(error,'status_code',None),'seconds':round(time.perf_counter()-start,3),
                                          'provider_message':str(error)[:1200] if isinstance(error,GeminiError) else 'Structured generation failed'}
        attempts.append(record);dump(out/'attempts.json',attempts);print(json.dumps(record),flush=True)
        if record.get('http_status')==429:break
    records=[];pairs=[]
    error=lambda:{'error':'Inference unavailable after bounded attempts','allergen_results':[],'speech':''}
    for row in products:
        facts={}
        for view,ref in row['views'].items():
            key=f"{row['id']}_{view}_P1";fact=results.get(key)
            facts[view]={**fact,'identity_view':identity_view((ROOT/ref['image_path']).read_bytes())} if fact and 'verified' in fact else None
        for view,ref in row['views'].items():
            for pid,payload in PROFILES.items():
                profile=Profile(**payload);fact=facts[view];p1=describe([fact['verified']],profile) if fact else error()
                used=view=='partial' and bool(p1.get('needs_additional_image')) and fact is not None
                p2=pipeline.describe_facts([fact,facts['full']],profile) if used and facts['full'] else (error() if used else p1)
                for method in ['B0','B1','P1','P2']:
                    key=f"{row['id']}_{view}_{method}"+(f'_{pid}' if method=='B1' else '')
                    output=p1 if method=='P1' else p2 if method=='P2' else results.get(key,{}).get('output',error())
                    target=row['views']['full'] if method=='P2' and used else ref
                    dependencies=([f"{row['id']}_partial_P1",f"{row['id']}_full_P1"] if method=='P2' and used else [f"{row['id']}_{view}_P1"] if method=='P2' else [key])
                    records.append({'case_id':f"{row['id']}_{view}_{pid}",'product_id':row['id'],'view':view,'profile_id':pid,'method':method,
                                    'reference_view':'full' if method=='P2' and used else view,'used_second_image':used if method=='P2' else False,
                                    'recovery_dependent':any(k in recovered|inherited for k in dependencies),'output':output,'score':score(output,target,payload)})
                if view=='partial':pairs.append({'product_id':row['id'],'profile_id':pid,'merge_blocked':p2.get('merge_blocked',False),
                                                'before':score(p1,row['views']['full'],payload),'after':score(p2,row['views']['full'],payload)})
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    dump(out/'reverification_pairs.json',pairs)
    result={'scope':'secondary completed responses; successes reused, bounded network failures retried once','attempts':len(attempts),'recovered_jobs':sorted(recovered),
            'inherited_recovered_jobs':sorted(inherited),'quota_followup':args.quota_followup,
            'remaining_failed_jobs':[k for k in last if k not in results],'outputs':len(records),
            'tables':{view:{m:aggregate([r for r in records if r['method']==m and (view=='all' or r['view']==view)]) for m in ['B0','B1','P1','P2']} for view in ['all','full','partial']},
            'before_same_full_reference':aggregate([r['before'] for r in pairs]),'after_same_full_reference':aggregate([r['after'] for r in pairs]),
            'merge_blocked':sum(r['merge_blocked'] for r in pairs),'budget_after':summary()}
    dump(out/'summary.json',result);print(json.dumps({'recovered_jobs':result['recovered_jobs'],'remaining':result['remaining_failed_jobs'],'budget':summary()},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
