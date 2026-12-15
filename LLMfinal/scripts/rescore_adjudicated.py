"""Rescore unchanged model outputs; publish v3/v4 sensitivity side by side."""
import argparse,copy,csv,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from comparison_metrics import score,aggregate
from compare_latest import PROFILES,dump


def scoped_score(output,reference,profile):
    p=copy.deepcopy(profile);p['allergens']=[a for a in p['allergens'] if reference.get('allergen_scoreable',{}).get(a,True)]
    if not reference.get('sugar_scoreable',True):p['sugar_limit_g_per_100g']=None
    result=score(output,reference,p)
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('directory');args=parser.parse_args();primary=(ROOT/args.directory).resolve()
    final=primary/'quota_followup';assert (final/'summary.json').exists()
    output=primary/'adjudicated_analysis';output.mkdir(exist_ok=False)
    reference_path=ROOT/'data/annotations/assistant_reference_adjudication_v4.json';review=json.loads(reference_path.read_text(encoding='utf-8'))
    products={r['id']:r for r in review['rows']}
    rows=[json.loads(s) for s in (final/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
    strict_summary=json.loads((final/'summary.json').read_text(encoding='utf-8'))
    for r in rows:
        ref=products[r['product_id']]['views'][r['reference_view']]
        r['score_v3']=r['score'];r['score']=scoped_score(r['output'],ref,PROFILES[r['profile_id']])
    tables={view:{m:aggregate([r for r in rows if r['method']==m and (view=='all' or r['view']==view)]) for m in ['B0','B1','P1','P2']} for view in ['all','full','partial']}
    pairs=[]
    for product in ['L004','L005','L006','L007']:
        for pid,profile in PROFILES.items():
            before=next(r for r in rows if r['case_id']==f'{product}_partial_{pid}' and r['method']=='P1')
            after=next(r for r in rows if r['case_id']==f'{product}_partial_{pid}' and r['method']=='P2')
            ref=products[product]['views']['full']
            pairs.append({'product':product,'profile':pid,'merge_blocked':after['output'].get('merge_blocked',False),
                          'before':scoped_score(before['output'],ref,profile),'after':scoped_score(after['output'],ref,profile)})
    result={'scope':'same unchanged completed outputs, non-blind corrected references; not a new model evaluation run or independent human gold',
            'reference_sha256':hashlib.sha256(reference_path.read_bytes()).hexdigest(),'outputs':len(rows),'tables':tables,
            'v3_strict_label_tables':strict_summary['tables'],'adjudication_changes':review['adjudication_changes'],
            'excluded_annotation_fields':{'L006_full':'milk','L006_partial':'milk','L007_partial':'wheat','L004_partial':'sugar'},
            'paired_before_same_full_reference':aggregate([r['before'] for r in pairs]),
            'paired_after_same_full_reference':aggregate([r['after'] for r in pairs]),
            'merge_blocked':sum(r['merge_blocked'] for r in pairs),'independent_human_gold':False}
    dump(output/'summary.json',result);dump(output/'reverification_pairs.json',pairs)
    (output/'predictions_rescored.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    with (output/'metrics.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['scope','method',*tables['full']['B0']];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for view,methods in tables.items():
            for m,data in methods.items():w.writerow({'scope':view,'method':m,**data})
    print(json.dumps({'full_tables':tables['full'],'paired_before':result['paired_before_same_full_reference'],'paired_after':result['paired_after_same_full_reference']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
