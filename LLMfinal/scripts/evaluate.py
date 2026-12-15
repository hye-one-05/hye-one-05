"""Run the frozen 8-product / 3-profile / 2-screen-condition comparison."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import csv
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes.baselines import run_baseline
from eyes.budget import summary
from eyes.metrics import aggregate,score_output
from eyes.personalization import Profile,describe
from eyes.pipeline import extract_image,describe_facts
from eyes.identity import identity_view
from eyes.gemini import GeminiError

PROFILES={'A':{'allergens':['우유'],'avoid_ingredients':[],'sugar_limit_g_per_100g':None},
          'B':{'allergens':['땅콩'],'avoid_ingredients':[],'sugar_limit_g_per_100g':None},
          'C':{'allergens':['밀'],'avoid_ingredients':[],'sugar_limit_g_per_100g':10}}


def bounded_call(function, label):
    """One explicit timeout retry in this evaluator, charged/reserved separately."""
    for attempt in range(2):
        try:return function()
        except GeminiError as error:
            if error.status_code is None and attempt==0:
                print(f'TIMEOUT_RETRY_ONCE {label}',flush=True)
                continue
            return {'error':str(error),'http_status':error.status_code}
        except ValueError as error:
            return {'error_type':type(error).__name__,'error':'Invalid model output'}


def main():
    run_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out=ROOT/'experiments/evaluation'/run_id;out.mkdir(parents=True)
    manifest=json.loads((ROOT/'data/manifests/catalog.json').read_text(encoding='utf-8'))
    products=[x for x in manifest if x['split']=='evaluation']
    frozen_paths=[ROOT/'prompts/extract_product_v2.txt',*sorted((ROOT/'src/eyes').glob('*.py')),ROOT/'data/manifests/catalog.json',Path(__file__)]
    freeze={'run_id':run_id,'profiles':PROFILES,'products':[p['id'] for p in products],
            'files':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in frozen_paths},
            'reference_status':'assistant_visual_review_user_pending_not_human_gold',
            'scope':'official_page_capture_and_partial_screen_reverification_simulation'}
    (out/'frozen_config.json').write_text(json.dumps(freeze,ensure_ascii=False,indent=2),encoding='utf-8')
    for path in frozen_paths:
        target=out/'source_snapshot'/path.relative_to(ROOT)
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
    records=[]
    def save():
        (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    for product in products:
        print(f"START {product['id']}",flush=True)
        facts={}
        for view,pathkey in [('partial','partial_image_path'),('full','image_path')]:
            data=(ROOT/product[pathkey]).read_bytes()
            facts[view]=bounded_call(lambda:extract_image(data),f"{product['id']}_{view}_P1")
            if 'verified' in facts[view]:facts[view]['identity_view']=identity_view(data)
            # Baselines use no OCR and no source metadata; only virtual profile for B1.
            jobs=[('B0',None)]+[('B1',pid) for pid in PROFILES]
            def execute(job):
                method,pid=job
                return job,bounded_call(lambda:run_baseline(data,method,Profile(**PROFILES[pid or 'A'])),f"{product['id']}_{view}_{method}_{pid}")
            with ThreadPoolExecutor(max_workers=2) as pool:
                baseline_results=dict(pool.map(execute,jobs))
            for pid,payload in PROFILES.items():
                profile=Profile(**payload)
                p1=describe([facts[view]['verified']],profile) if 'verified' in facts[view] else {'error':'Image extraction failed','speech':'','allergen_results':[],'needs_additional_image':True}
                methods={method:baseline_results[(method,pid if method=='B1' else None)].get('output',{'error':'Baseline request failed','speech':'','allergen_results':[]}) for method in ['B0','B1']}
                methods['P1']=p1
                used_second=False
                if view=='partial' and p1['needs_additional_image']:
                    if 'full' not in facts:facts['full']=bounded_call(lambda:extract_image((ROOT/product['image_path']).read_bytes()),f"{product['id']}_full_P2")
                    if 'verified' in facts['full'] and 'identity_view' not in facts['full']:
                        facts['full']['identity_view']=identity_view((ROOT/product['image_path']).read_bytes())
                    methods['P2']=describe_facts([facts['partial'],facts['full']],profile) if 'verified' in facts['partial'] and 'verified' in facts['full'] else {'error':'Image extraction failed','speech':'','allergen_results':[]}
                    used_second=True
                else:methods['P2']=p1
                for method,output in methods.items():
                    reference=product['visible_reference'] if view=='full' or (method=='P2' and used_second) else product['partial_visible_reference']
                    score=score_output(output,reference,payload)
                    if output.get('error'):
                        score.update(decision_correct=0,critical_recalled=0,priority_correct=0)
                    record={'case_id':f"{product['id']}_{pid}_{view}",'product_id':product['id'],'profile_id':pid,
                            'condition':view,'method':method,'used_second_image':used_second if method=='P2' else False,
                            'output':output,'reference_status':freeze['reference_status'],
                            'score':score}
                    records.append(record)
            save()
            print(f"DONE {product['id']} {view}; outputs={len(records)}; estimated_budget={summary()['estimated_krw']}",flush=True)
    totals={method:aggregate([r for r in records if r['method']==method]) for method in ['B0','B1','P1','P2']}
    for method in totals:
        totals[method]['failed_cases']=sum(bool(r['output'].get('error')) for r in records if r['method']==method)
    report={'run_id':run_id,'status':'provisional_automatic_metrics_user_reference_review_pending',
            'scope':freeze['scope'],'independent_products':len(products),'cases_per_method':len(products)*6,
            'methods':totals,'budget':summary(),
            'limitations':['No independently human-verified gold','No real package photos','All sugar and cross-contact labels unavailable',
                           'Structured claim checks and wording flags are not manually verified UCR/FRR','P2 gets additional visual information',
                           'Same product repeated across profiles/conditions; not 48 independent products']}
    (out/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'manual_review.csv').open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.writer(file);writer.writerow(['case_id','method','speech','decision_correct_auto','manual_claim_review','manual_unsafe_review','reviewer'])
        for r in records:writer.writerow([r['case_id'],r['method'],r['output'].get('speech',''),r['score']['decision_correct'],'','',''])
    (ROOT/'experiments/evaluation/latest.json').write_text(json.dumps({'directory':str(out.relative_to(ROOT))},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__':main()
