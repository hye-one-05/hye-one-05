"""Frozen, bounded Free comparison. References never enter inference calls."""
import argparse,hashlib,json,re,sys,threading,time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import baselines,pipeline,shopping,gemini,verification
from eyes.budget import summary
from eyes.config import MODEL,api_mode,FREE_DAILY_CALL_LIMIT
from eyes.personalization import Profile
from eyes.cache_policy import CacheMissError
from eyes.imaging import prepare_image
from eyes.identity import identity_view
from comparison_metrics import aggregate
from rescore_adjudicated import scoped_score

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

class FreeGate:
    """Counts every physical request, including an internal 503 retry."""
    def __init__(self,limit):
        self.limit=limit;self.attempts=0;self.quota_stopped=False;self.lock=threading.Lock();self.original=gemini.request_json
    def call(self,*args,**kwargs):
        with self.lock:
            if not self.limit or self.quota_stopped or self.attempts>=self.limit:raise CacheMissError('이번 실행의 새 무료 호출 상한에 도달했습니다.')
            if api_mode()!='free':raise CacheMissError('사용자 확인 Free 모드가 아니어서 생성하지 않습니다.')
            self.attempts+=1
        try:return self.original(*args,**kwargs)
        except gemini.GeminiError as error:
            if error.status_code==429:
                with self.lock:self.quota_stopped=True
            raise

def inference_one(row,method,profile,allow_generation):
    data=verification.image_path(row['id']).read_bytes();started=time.perf_counter()
    try:
        if method=='VLM_ONLY':
            fact=baselines.run_baseline(data,'B1',profile,max_output_tokens=4096,allow_generation=allow_generation)
            output=fact['output'];provenance={'model':fact['model'],'model_version':fact.get('model_version'),'cache_hit':fact['cache_hit'],
                'prompt_sha256':fact['prompt_sha256'],'original_generation_seconds':fact.get('latency_seconds')}
        elif method=='EVIDENCE_NO_DB':
            fact=pipeline.extract_image(data,allow_generation=allow_generation);fact['identity_view']=identity_view(data)
            output=shopping.describe_facts([fact],profile)
            provenance={'model':fact['model'],'model_version':fact.get('model_version'),'cache_hit':fact['cache_hit'],
                'prompt_sha256':fact['prompt_sha256'],'original_generation_seconds':fact.get('latency_seconds')}
        else:
            output,facts=shopping.analyze(data,profile,allow_generation=allow_generation)
            fact=facts[-1];provenance={'model':output['model'],'cache_hit':output['cache_hit'],'source_mode':output['source_mode'],
                'model_version':fact.get('model_version'),'prompt_sha256':fact.get('prompt_sha256'),
                'catalog_id':(fact.get('catalog_record') or {}).get('id')}
        return {'id':row['id'],'method':method,'status':'complete','output':output,'provenance':provenance,
                'wall_seconds_this_run':round(time.perf_counter()-started,3)}
    except CacheMissError:
        return {'id':row['id'],'method':method,'status':'unavailable_without_generation','wall_seconds_this_run':round(time.perf_counter()-started,3)}
    except Exception as error:
        return {'id':row['id'],'method':method,'status':'error','error_type':type(error).__name__,
                'http_status':getattr(error,'status_code',None),'wall_seconds_this_run':round(time.perf_counter()-started,3)}

def human_reference(value):
    sugar=value['sugar'];basis=sugar.get('basis') or ''
    match=re.search(r'(\d+(?:\.\d+)?)\s*(g|그램|ml)',basis,re.I)
    return {'allergens':{x['allergen']:x['decision'] if x['decision']!='UNSCORABLE' else 'UNKNOWN' for x in value['allergens']},
        'allergen_scoreable':{x['allergen']:x['decision']!='UNSCORABLE' for x in value['allergens']},
        'sugar_scoreable':sugar['status']!='UNSCORABLE' and (sugar['status']!='VERIFIED' or bool(match)),
        'sugar':{'value_g':sugar.get('value_g'),'basis_amount':float(match[1]) if match else None,
                 'basis_unit':('g' if match[2]=='그램' else match[2].lower()) if match else None},'net_quantity':value.get('net_quantity')}

def compare(rows,refs,profile,methods):
    # Paired denominator: never compare a method's easy successful subset with
    # another method's failures or absent references.
    paired=[sid for sid in refs if all(any(r['id']==sid and r['method']==m and r['status']=='complete' for r in rows) for m in methods)]
    results={}
    for method in methods:
        chosen=[r for r in rows if r['id'] in paired and r['method']==method]
        results[method]=aggregate([scoped_score(r['output'],refs[r['id']],profile) for r in chosen]) if chosen else None
    return {'paired_products':len(paired),'paired_ids':paired,'methods':results,
        'scope':'same image-visible reference; DB gets extra external source information; disagreement is not proof of hallucination or ingredient absence; automatic speech flags need human claim review'}

def score_run(directory):
    frozen=json.loads((directory/'frozen_config.json').read_text(encoding='utf-8'))
    rows=[json.loads(x) for x in (directory/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
    protocol=frozen['protocol'];refs={};provenance=[]
    for row in protocol['samples']:
        value=verification.current(row['id'])
        if value and value['image_sha256']==row['image_sha256']:
            refs[row['id']]=human_reference(value)
            provenance.append({'id':row['id'],'revision':value['revision'],'output_blind_self_reported':value['output_blind_self_reported'],
                'independent_human_self_reported':value['independent_human_self_reported'],
                'review_mode':value.get('review_mode','manual'),'assistance_source':value.get('assistance_source'),
                'assistance_source_sha256':value.get('assistance_source_sha256')})
    provisional=json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))
    provisional_refs={}
    for product in provisional['rows']:
        row=next((x for x in protocol['samples'] if x['id']==product['id']),None)
        if row and product['views']['full']['image_sha256']==row['image_sha256']:provisional_refs[row['id']]=product['views']['full']
    out=directory/'scoring'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    result={'human_reviewed_products':len(refs),'human_reference_versions':provenance,
        'primary':compare(rows,refs,protocol['profile'],protocol['methods']) if refs else None,
        'provisional_nonblind':compare(rows,provisional_refs,protocol['profile'],protocol['methods']),
        'reference_sha256':digest(ROOT/'data/annotations/assistant_reference_adjudication_v4.json'),
        'scoring_source_sha256':digest(Path(__file__)),
        'independent_test':False,'scope':'reused known images; human review and automatic claim review are distinct; no physical camera or safety validation'}
    dump(out/'metrics.json',result);dump(directory/'latest_scoring.json',{'directory':out.relative_to(ROOT).as_posix()})
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--allow-free-generation',action='store_true');parser.add_argument('--max-new-calls',type=int,default=0)
    parser.add_argument('--run-id');parser.add_argument('--rescore',type=Path);args=parser.parse_args()
    if args.rescore:
        directory=args.rescore.resolve()
        if not directory.is_relative_to((ROOT/'experiments/service_verification').resolve()):raise ValueError('검증 실행 폴더를 지정해 주세요.')
        result=score_run(directory);print(json.dumps({'human_reviewed':result['human_reviewed_products'],'primary_pending':result['primary'] is None}));return
    if not 0<=args.max_new_calls<=FREE_DAILY_CALL_LIMIT:raise ValueError('새 호출 상한은 0~20회입니다.')
    if args.max_new_calls and not args.allow_free_generation:raise ValueError('새 호출은 Free 실행 옵션이 필요합니다.')
    protocol=verification.protocol();profile=Profile(**protocol['profile'])
    run_id=args.run_id or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',run_id):raise ValueError('실행 ID 형식이 맞지 않습니다.')
    directory=ROOT/'experiments/service_verification'/run_id;directory.mkdir(parents=True,exist_ok=False)
    frozen_paths=[*sorted((ROOT/'src/eyes').glob('*.py')),ROOT/'prompts/extract_product_v2.txt',ROOT/'data/manifests/service_verification_v1.json',
        *sorted((ROOT/'data/products').glob('*.json')),Path(__file__),ROOT/'scripts/comparison_metrics.py',ROOT/'scripts/rescore_adjudicated.py']
    hashes={p.relative_to(ROOT).as_posix():digest(p) for p in frozen_paths}
    before=summary();gate=FreeGate(args.max_new_calls if args.allow_free_generation else 0)
    dump(directory/'frozen_config.json',{'protocol':protocol,'model':MODEL,'baseline_output_limit':4096,'files':hashes,'budget_before':before,
         'mode':'bounded_free' if gate.limit else 'offline','max_new_calls':gate.limit,'human_reference_not_sent_to_models':True})
    for path in frozen_paths:
        target=directory/'source_snapshot'/path.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
    results=[];started=time.perf_counter();lock=threading.Lock()
    def keep(result):
        with lock:
            results.append(result)
            (directory/'predictions.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in results),encoding='utf-8')
        print(json.dumps({k:result[k] for k in ['id','method','status']},ensure_ascii=False),flush=True)
        return result
    allow=bool(gate.limit)
    with patch('eyes.baselines.request_json',side_effect=gate.call),patch('eyes.gemini.request_json',side_effect=gate.call),ThreadPoolExecutor(max_workers=1) as pool:
        pending=[pool.submit(lambda row=row:keep(inference_one(row,'VLM_ONLY',profile,allow))) for row in protocol['samples']]
        for row in protocol['samples']:
            keep(inference_one(row,'EVIDENCE_NO_DB',profile,allow))
            keep(inference_one(row,'EYES_DB',profile,allow))
        for future in pending:future.result()
    for name,value in hashes.items():assert digest(ROOT/name)==value,'Frozen source changed: '+name
    after=summary();scored=score_run(directory)
    result={'products':len(protocol['samples']),'rows':len(results),'status_counts':{m:dict(Counter(r['status'] for r in results if r['method']==m)) for m in protocol['methods']},
        'free_requests_in_this_process':gate.attempts,'global_generation_delta':after['generation_attempts']-before['generation_attempts'],
        'quota_stopped':gate.quota_stopped,'budget_after':after,'wall_seconds':round(time.perf_counter()-started,3),
        'human_reviewed_products':scored['human_reviewed_products'],'primary_metrics_pending':scored['primary'] is None,
        'provisional_paired_products':scored['provisional_nonblind']['paired_products'],'scope':'current service comparison on reused public images; cached/fresh provenance recorded; not new heldout, real camera or a speed ranking'}
    dump(directory/'summary.json',result);dump(ROOT/'experiments/service_verification/latest.json',{'directory':directory.relative_to(ROOT).as_posix()})
    print(json.dumps({'finished':directory.relative_to(ROOT).as_posix(),**result},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
