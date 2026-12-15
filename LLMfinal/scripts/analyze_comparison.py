"""Scope-specific tables and fixed-reference paired effects; no inference."""
import argparse,csv,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from comparison_metrics import aggregate


def main():
    parser=argparse.ArgumentParser();parser.add_argument('directory');args=parser.parse_args();out=(ROOT/args.directory).resolve()
    assert out.is_relative_to(ROOT/'experiments/comparison_v3')
    config=json.loads((out/'frozen_config.json').read_text(encoding='utf-8'))
    for name,digest in config['files'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
    records=[json.loads(x) for x in (out/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
    pairs=json.loads((out/'reverification_pairs.json').read_text(encoding='utf-8'))
    tables={view:{m:aggregate([r for r in records if r['method']==m and (view=='all' or r['view']==view)]) for m in ['B0','B1','P1','P2']} for view in ['all','full','partial']}
    response_stats={}
    for m in ['B0','B1','P1']:
        paths=[p for p in (out/'responses').glob('*.json') if ('_'+m) in p.stem]
        rows=[json.loads(p.read_text(encoding='utf-8')) for p in paths]
        response_stats[m]={'unique_completed_responses':len(rows),'model_versions':sorted({r.get('model_version') or 'not_returned' for r in rows}),
                           'generation_cache_hits':sum(r.get('cache_hit',False) for r in rows),
                           'ocr_base_cache_hits':sum(r.get('ocr',{}).get('cache_hit',False) for r in rows) if m=='P1' else None,
                           'seconds':[r['latency_seconds'] for r in rows]}
    positive_pairs=[r for r in pairs if r['before']['known_positive_total']]
    data={'scope':'supplementary calculations over unchanged frozen outputs; same input scope tables separate information advantage',
          'tables':tables,'response_stats':response_stats,'positive_full_reference_pairs':len(positive_pairs),
          'paired_allergy_delivery_gain':sum(r['after']['known_positive_recalled']-r['before']['known_positive_recalled'] for r in pairs),
          'paired_allergy_delivery_loss_cases':sum(r['after']['known_positive_recalled']<r['before']['known_positive_recalled'] for r in pairs),
          'paired_sugar_value_basis_gain':sum(r['after']['sugar_value_basis_correct']-r['before']['sugar_value_basis_correct'] for r in pairs),
          'always_unknown_accuracy_by_scope':{v:(sum(r['score']['unknown_reference_total'] for r in records if r['method']=='P1' and (v=='all' or r['view']==v))/sum(r['score']['decision_total'] for r in records if r['method']=='P1' and (v=='all' or r['view']==v))) for v in ['all','full','partial']},
          'warning':'High overall accuracy can be dominated by UNKNOWN references; inspect positive recall and raw counts.'}
    (out/'analysis.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'metrics.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['scope','method',*next(iter(tables['all'].values())).keys()];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for view,methods in tables.items():
            for method,values in methods.items():w.writerow({'scope':view,'method':method,**values})
    print(json.dumps({'full_scope':tables['full'],'gain':data['paired_allergy_delivery_gain'],'unknown_only_accuracy':data['always_unknown_accuracy_by_scope']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
