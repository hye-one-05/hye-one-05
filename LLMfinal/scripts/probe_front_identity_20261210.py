"""Paired retrieval diagnosis; both versions receive identical actual OCR."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eyes import product_db
from eyes.imaging import prepare_image
from eyes.ocr import read_image


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def module(path, name):
    spec = importlib.util.spec_from_file_location('eyes.'+name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cohort', choices=('trace17', 'base60'), required=True)
    args = parser.parse_args()
    root = ROOT / 'experiments/front_identity_20261210'
    target = root / (args.cohort + '_paired.json')
    if target.exists():
        raise FileExistsError('Preserve earlier evidence.')
    files = [ROOT/'src/eyes'/n for n in ('front_lookup.py', 'front_fields.py', 'identity_brands.py')]
    immutable = {p: sha(p) for p in files}
    before = module(root/'baseline_source/front_lookup.py', 'before_identity_20261210')
    after = module(ROOT/'src/eyes/front_lookup.py', 'after_identity_20261210')
    if args.cohort == 'trace17':
        source = ROOT/'experiments/front_development_20261201/new_development_after/rows.json'
        cases = read(source)
    else:
        source = ROOT/'experiments/front_evaluation_20261201_v2/dataset.json'
        cases = [c for c in read(source)['cases'] if c['split']=='frozen_evaluation']
    immutable[source] = sha(source)
    products = product_db.load_products()
    rows = []
    deny = AssertionError('No external model calls allowed.')
    with patch('eyes.gemini.request_json', side_effect=deny):
        for i, case in enumerate(cases):
            expected = case.get('expected_id') or case['product_id']
            if args.cohort == 'trace17':
                lines = [dict(line) for step in case['trace'] for line in step['lines']]
            else:
                path = ROOT/case['path']
                assert sha(path)==case['image_sha256']
                prepared, _ = prepare_image(path.read_bytes())
                lines = read_image(prepared, cache=False)['lines']
            observed = product_db.identity({'lines': lines})
            phases = {}
            for phase, impl in [('before', before), ('after', after)]:
                with patch('eyes.front_lookup.suggest', impl.suggest):
                    match = product_db.lookup(observed, products)
                actual = (match.get('product') or {}).get('id')
                ids = [c['id'] for c in match.get('front_candidates', [])]
                phases[phase] = {'actual_id': actual, 'candidate_ids': ids,
                    'included': actual==expected or expected in ids,
                    'correct_auto': actual==expected, 'wrong_auto': bool(actual and actual!=expected)}
            rows.append({'index': i, 'expected_id': expected, 'name': case['name'],
                         'ocr_lines': lines, 'phases': phases})
            if (i+1)%10==0:
                print(json.dumps({'cohort': args.cohort, 'processed': i+1, 'total': len(cases)}), flush=True)
    assert all(sha(p)==h for p,h in immutable.items())
    result = {'cohort': args.cohort, 'cases': len(rows), 'new_api_calls': 0,
        'new_ocr_calls': len(rows) if args.cohort=='base60' else 0,
        'scope': 'Known development/public-photo regression. Both versions use identical evidence; base60 uses one fresh base OCR only, not the complete camera pipeline, independent accuracy, or a speed benchmark.',
        'methods': {phase: {metric: sum(row['phases'][phase][metric] for row in rows)
                           for metric in ('included','correct_auto','wrong_auto')} for phase in ('before','after')},
        'immutable_inputs_and_sources': {str(p.relative_to(ROOT)): h for p,h in immutable.items()}, 'rows': rows}
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('rows','immutable_inputs_and_sources')},ensure_ascii=False), flush=True)


if __name__=='__main__':
    main()
