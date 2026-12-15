"""Offline retrieval regression on identical saved OCR, not new camera accuracy."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eyes import product_db


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('before', 'after'))
    args = parser.parse_args()
    directory = ROOT / 'experiments/front_identity_20261210'
    source = ROOT / 'experiments/front_refine_v5/comparison_release/after/front_results.json'
    original_sha = sha(source)
    original = json.loads(source.read_text(encoding='utf-8-sig'))
    out = directory / (args.phase + '_replay25.json')
    if out.exists():
        raise FileExistsError('Preserve earlier run.')
    rows = []
    deny = AssertionError('Only saved OCR and local DB are permitted.')
    with patch('eyes.ocr._load_engine', side_effect=deny), patch('eyes.gemini.request_json', side_effect=deny):
        products = product_db.load_products()
        for index, case in enumerate(original):
            # The legacy trace is fixed for both versions. Combining its passes
            # evaluates retrieval given the same evidence, not scheduling/speed.
            lines = [dict(line) for step in case['trace'] for line in step['lines']]
            observed = product_db.identity({'lines': lines})
            match = product_db.lookup(observed, products)
            actual = (match.get('product') or {}).get('id')
            candidates = [item['id'] for item in match.get('front_candidates', [])]
            expected = case.get('expected_id')
            rows.append({'index': index, 'name': case['name'], 'expected_id': expected,
                         'actual_id': actual, 'candidate_ids': candidates,
                         'must_abstain': case.get('must_abstain', False),
                         'source_expected_included': bool(expected and (actual == expected or expected in candidates)),
                         'source_correct_auto': bool(actual and actual == expected),
                         'source_wrong_auto': bool(actual and actual != expected),
                         'unsafe_auto_on_abstention_case': bool(actual and case.get('must_abstain'))})
    assert sha(source) == original_sha
    result = {'scope': 'Known development 25-case saved actual OCR retrieval replay. Not a fresh/independent test or latency benchmark.',
              'phase': args.phase, 'cases': len(rows), 'new_api_calls': 0, 'new_ocr_calls': 0,
              'input_trace_sha256': original_sha, 'input_unchanged': True,
              'source_hashes': {n: sha(ROOT / 'src/eyes' / n) for n in ['front_lookup.py', 'front_fields.py', 'identity_brands.py']},
              'original12_included': sum(x['source_expected_included'] for x in rows[:12]),
              'original12_correct_auto': sum(x['source_correct_auto'] for x in rows[:12]),
              'wrong_auto': sum(x['source_wrong_auto'] for x in rows),
              'unsafe_auto_on_abstention_cases': sum(x['unsafe_auto_on_abstention_case'] for x in rows),
              'rows': rows}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'rows'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
