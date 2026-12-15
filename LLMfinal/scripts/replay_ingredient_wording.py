"""Replay frozen observations after local guard/wording checks; zero generation."""
from datetime import datetime,timezone
import csv,hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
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
    out=parent/'current_rule_replay'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True,exist_ok=False)
    reference=ROOT/'data/annotations/assistant_reference_adjudication_v4.json'
    products={r['id']:r for r in json.loads(reference.read_text(encoding='utf-8'))['rows']}
    before=summary();facts={}
    for p in (parent/'responses').glob('*.json'):
        pid,view=p.stem.split('_');fact=json.loads(p.read_text(encoding='utf-8'))
        fact['verified']=pipeline.check_observation(fact['observation'],fact['ocr'],fact['image_id'])
        fact['identity_view']=identity_view((ROOT/products[pid]['views'][view]['image_path']).read_bytes());facts[p.stem]=fact
    rows=[json.loads(s) for s in (parent/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('No VLM calls in wording replay')):
        for r in rows:
            if r['method'] in ['B0','B1'] or r['output'].get('error'):continue
            fact=facts[f"{r['product_id']}_{r['view']}"];profile=Profile(**PROFILES[r['profile_id']])
            output=pipeline.describe_facts([fact,facts[r['product_id']+'_full']],profile) if r['used_second_image'] else describe([fact['verified']],profile)
            assert output['allergen_results']==r['output']['allergen_results']
            score=scoped_score(output,products[r['product_id']]['views'][r['reference_view']],PROFILES[r['profile_id']])
            assert score==r['score'],'Local guard/wording patch changed benchmark metrics; review separately'
            r.update(output=output,score=score)
    assert summary()['generation_attempts']==before['generation_attempts']
    source=[*sorted((ROOT/'src/eyes').glob('*.py')),*sorted((ROOT/'web').glob('*')),*sorted((ROOT/'tests').glob('*.py')),ROOT/'app.py',ROOT/'prompts/extract_product_v2.txt',Path(__file__)]
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source}
    dump(out/'source_hashes.json',hashes)
    for p in source:
        t=out/'source_snapshot'/p.relative_to(ROOT);t.parent.mkdir(parents=True,exist_ok=True);t.write_bytes(p.read_bytes())
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    result=json.loads((parent/'summary.json').read_text(encoding='utf-8'))
    result.update(scope='same seven fresh successful observations; local zero-ratio/source guard and Korean wording replay; initial failed case and failed availability recovery remain failures',
                  generation_run_directory=parent.relative_to(ROOT).as_posix(),failed_generation_cases=['L007_partial'],
                  latest_recovery={'status':'failed','http_status':503,'requests':1},wording_only_replay=False,deterministic_rule_replay=True,new_vlm_calls_in_replay=0,
                  metrics_identical_to_parent=True,budget_after=summary())
    dump(out/'summary.json',result)
    with (out/'metrics.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['version','scope','method',*result['tables']['full']['P1']]);writer.writeheader()
        for version,table in [('old',result['old_tables']),('v5.1-wording',result['tables'])]:
            for scope,methods in table.items():
                for method,values in methods.items():writer.writerow({'version':version,'scope':scope,'method':method,**values})
    dump(ROOT/'experiments/ingredient_v5/latest.json',{'directory':out.relative_to(ROOT).as_posix(),'generation_run_directory':parent.relative_to(ROOT).as_posix(),'status':'partial_generation_failure_preserved'})
    print(json.dumps({'directory':out.relative_to(ROOT).as_posix(),'new_vlm_calls':0,'metrics_unchanged':True}))

if __name__=='__main__':main()
