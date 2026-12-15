"""Run actual image extraction tests; references never enter worker inference."""
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime,timezone
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def extract(path):
    from eyes.pipeline import extract_image
    try:return extract_image(Path(path).read_bytes())
    except Exception as error:return {'error_type':type(error).__name__,'error':str(error)[:250]}


def main():
    from eyes.budget import summary
    from eyes.personalization import Profile,describe
    parser=argparse.ArgumentParser();parser.add_argument('--split',choices=['development','evaluation'],required=True);args=parser.parse_args()
    rows=[r for r in json.loads((ROOT/'data/manifests/label_catalog.json').read_text(encoding='utf-8')) if r['split']==args.split]
    out=ROOT/'experiments/label_checks'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    paths=[ROOT/r['image_path'] for r in rows]
    frozen=[ROOT/'data/manifests/label_catalog.json',ROOT/'prompts/extract_product_v2.txt',*sorted((ROOT/'src/eyes').glob('*.py'))]
    config={'scope':'provisional engineering tests of manufacturer label/design images; no camera or independent human gold',
            'split':args.split,'ids':[r['id'] for r in rows],'files':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in frozen},'budget_before':summary()}
    (out/'config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    for path in frozen:
        target=out/'source_snapshot'/path.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
    results=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
        for row,fact in zip(rows,pool.map(extract,[str(p) for p in paths])):
            if 'error' in fact:result={'id':row['id'],**fact}
            else:
                outputs={a:describe([fact['verified']],Profile(allergens=[a],sugar_limit_g_per_100g=10)) for a in ['우유','땅콩','밀']}
                decisions={a:outputs[a]['allergen_results'][0]['decision'] for a in outputs}
                expected=row['visible_reference'];observed_sugar=fact['verified']['sugar']
                result={'id':row['id'],'image_id':fact['image_id'],'decisions':decisions,'expected_decisions':expected['profile_allergens'],
                        'decision_matches':{a:decisions[a]==expected['profile_allergens'][a] for a in outputs},
                        'sugar':observed_sugar,'expected_sugar':expected['sugar'],
                        'sugar_value_matches':(observed_sugar or {}).get('value_g')==expected['sugar']['value_g'],
                        'outputs':outputs,'cache_hit':fact['cache_hit'],'latency_seconds':fact['latency_seconds']}
                (out/(row['id']+'_extraction.json')).write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
            results.append(result)
            (out/'checks.json').write_text(json.dumps({'config':config,'results':results,'budget_after':summary()},ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({k:v for k,v in result.items() if k not in ['outputs']},ensure_ascii=False),flush=True)
    print('LOG',out,flush=True)


if __name__=='__main__':main()
