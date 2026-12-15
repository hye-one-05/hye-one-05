"""One bounded availability recovery, preserving every original failure."""
from datetime import datetime,timezone
import csv,hashlib,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import pipeline
from eyes.identity import identity_view
from eyes.personalization import Profile,describe
from eyes.budget import summary
from compare_latest import PROFILES,dump
from comparison_metrics import aggregate
from rescore_adjudicated import scoped_score

def main():
    parent=ROOT/'experiments/ingredient_v5/comparison/20261121T044845Z'
    config=json.loads((parent/'frozen_config.json').read_text(encoding='utf-8'))
    for name,digest in config['files'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Frozen source changed'
    prior=json.loads((parent/'summary.json').read_text(encoding='utf-8'))
    assert prior['new_extractions']==7 and prior['failed_extractions']==1
    attempts=json.loads((parent/'attempts.json').read_text(encoding='utf-8'))
    assert attempts[-1]['key']=='L007_partial' and attempts[-1]['http_status']==503
    interval=time.time()-(parent/'summary.json').stat().st_mtime
    assert interval>=60,'At least 60 seconds required after original availability failure'
    out=parent/'availability_recovery';out.mkdir(exist_ok=False)
    dump(out/'config.json',{'scope':'single recovery of final 503 failure only; successful outputs unchanged; not a replacement primary run',
                          'max_new_requests':1,'interval_seconds':interval,'parent':parent.relative_to(ROOT).as_posix(),
                          'frozen_parent_config_sha256':hashlib.sha256((parent/'frozen_config.json').read_bytes()).hexdigest(),
                          'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'budget_before':summary()})
    ref_path=ROOT/'data/annotations/assistant_reference_adjudication_v4.json'
    products={r['id']:r for r in json.loads(ref_path.read_text(encoding='utf-8'))['rows']}
    product=products['L007'];view=product['views']['partial'];data=(ROOT/view['image_path']).read_bytes()
    assert hashlib.sha256(data).hexdigest()==view['image_sha256']
    pipeline.LOCAL=ROOT/'.local/ingredient_v5_recovery'
    start=time.perf_counter()
    try:
        fact=pipeline.extract_image(data);assert not fact['cache_hit'],'Recovery must be one fresh response'
        dump(out/'responses/L007_partial.json',fact)
    except Exception as error:
        dump(out/'failure.json',{'status':'error','error_type':type(error).__name__,'http_status':getattr(error,'status_code',None),
                                'seconds':time.perf_counter()-start,'budget_after':summary()})
        print('RECOVERY_FAILED',type(error).__name__,getattr(error,'status_code',None),flush=True);return
    rows=[json.loads(s) for s in (parent/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
    full=json.loads((parent/'responses/L007_full.json').read_text(encoding='utf-8'))
    full['identity_view']=identity_view((ROOT/product['views']['full']['image_path']).read_bytes());fact['identity_view']=identity_view(data)
    for pid,payload in PROFILES.items():
        p1=describe([fact['verified']],Profile(**payload));used=bool(p1['needs_additional_image'])
        p2=pipeline.describe_facts([fact,full],Profile(**payload)) if used else p1
        for method,output in [('P1',p1),('P2',p2)]:
            r=next(r for r in rows if r['case_id']==f'L007_partial_{pid}' and r['method']==method)
            r.update(output=output,reference_view='full' if method=='P2' and used else 'partial',used_second_image=method=='P2' and used)
            r['score']=scoped_score(output,product['views'][r['reference_view']],payload)
    pairs=[]
    for product_id in ['L004','L005','L006','L007']:
        for pid,payload in PROFILES.items():
            p1=next(r['output'] for r in rows if r['case_id']==f'{product_id}_partial_{pid}' and r['method']=='P1')
            p2=next(r['output'] for r in rows if r['case_id']==f'{product_id}_partial_{pid}' and r['method']=='P2')
            target=products[product_id]['views']['full']
            pairs.append({'product_id':product_id,'profile_id':pid,'merge_blocked':p2.get('merge_blocked',False),
                          'before':scoped_score(p1,target,payload),'after':scoped_score(p2,target,payload)})
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    tables={v:{m:aggregate([r for r in rows if r['method']==m and (v=='all' or r['view']==v)]) for m in ['B0','B1','P1','P2']} for v in ['all','full','partial']}
    result={**prior,'scope':'known benchmark; successful primary outputs plus one separately recorded availability recovery; nonblind v4 reference',
            'primary_new_extractions':7,'primary_failed_extractions':1,'recovery_new_requests':1,
            'new_extractions':8,'failed_extractions':0,'attempts':prior['attempts']+1,'tables':tables,
            'paired_before_same_full_reference':aggregate([r['before'] for r in pairs]),
            'paired_after_same_full_reference':aggregate([r['after'] for r in pairs]),
            'merge_blocked':sum(r['merge_blocked'] for r in pairs),'budget_after':summary()}
    dump(out/'summary.json',result);dump(out/'reverification_pairs.json',pairs)
    with (out/'metrics.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['version','scope','method',*tables['full']['P1']]);writer.writeheader()
        for version,table in [('old',result['old_tables']),('v5.1',tables)]:
            for scope,methods in table.items():
                for method,values in methods.items():writer.writerow({'version':version,'scope':scope,'method':method,**values})
    dump(out/'attempt.json',{'key':'L007_partial','status':'complete','seconds':time.perf_counter()-start,'parsing_notes':fact.get('parsing_notes',[])})
    for name,digest in config['files'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'Frozen source changed'
    dump(ROOT/'experiments/ingredient_v5/latest.json',{'directory':out.relative_to(ROOT).as_posix()})
    print(json.dumps({'directory':out.relative_to(ROOT).as_posix(),'new_extractions':8,'budget':summary()},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
