"""Recheck all label facts with current policy; forbid any paid generation."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes.budget import summary
from eyes.pipeline import extract_image
from eyes.personalization import Profile,describe


def main():
    rows=json.loads((ROOT/'data/manifests/label_catalog.json').read_text(encoding='utf-8'))
    before=summary();checks=[]
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('Cache-only check: generation forbidden')):
        for row in rows:
            fact=extract_image((ROOT/row['image_path']).read_bytes())
            outputs={a:describe([fact['verified']],Profile(allergens=[a],sugar_limit_g_per_100g=10)) for a in ['우유','땅콩','밀']}
            actual={a:outputs[a]['allergen_results'][0]['decision'] for a in outputs}
            checks.append({'id':row['id'],'split':row['split'],'cache_hit':fact['cache_hit'],
                           'actual':actual,'provisional_reference':row['visible_reference']['profile_allergens'],
                           'sugar':fact['verified']['sugar'],'reference_sugar':row['visible_reference']['sugar'],
                           'evidence_statuses':[{'field':x['field'],'value':x['value'],'status':x['status']} for x in fact['verified']['evidence']]})
    after=summary();assert before==after
    output={'at':datetime.now(timezone.utc).isoformat(),
            'scope':'cache-only current-policy recheck; no model rerun, no independent human gold, evaluation results not used to tune policy',
            'source_files':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'src/eyes').glob('*.py'))},
            'budget_before':before,'budget_after':after,'checks':checks}
    path=ROOT/'experiments/local_readiness/cached_label_checks.json';path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    for check in checks:print(json.dumps({k:v for k,v in check.items() if k not in ['evidence_statuses']},ensure_ascii=False))
    print('Paid generations: 0')


if __name__=='__main__':main()
