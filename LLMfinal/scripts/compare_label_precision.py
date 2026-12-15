"""Versioned current-rule replay of saved OCR; no engines, images, keys or DB.

The frozen reproduction script and its expected results remain historical.
This comparison deliberately reports changed outputs in a new directory.
Reference annotations are passed only to scoring, after inference completes.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib
import json
from pathlib import Path
import sys
import types
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

from compare_vlm_visual_contribution import final_output, score_alternatives
from eyes.ingredient_evidence import VERSION as INGREDIENT_VERSION, MAPPING_SOURCES
from eyes.label_ablation import common_ocr
from eyes.observation_parsing import parse_observation
from eyes.ocr_rules import VERSION as RULE_VERSION, extract_ocr_observation
from eyes.personalization import Profile
from label_ablation_metrics import aggregate

DATA = ROOT / 'data/evaluation/label_regions_20261211'
METHODS = ('A_SHARED', 'B_LOCAL_CROPS', 'C_IMAGE_REGIONS', 'D_TEXT_REGIONS')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Inputs:
    def __init__(self):
        self.hashes = {}

    def read(self, path):
        path = path.resolve()
        self.hashes[path] = sha(path)
        return json.loads(path.read_text(encoding='utf-8-sig'))

    def unchanged(self):
        if any(sha(path) != digest for path, digest in self.hashes.items()):
            raise ValueError('A replay input changed during the comparison.')


def load_baseline(inputs):
    """Import the unchanged last pre-precision rules under a separate package."""
    snapshot = ROOT / 'experiments/label_regions_20261211/replay_ingredient_boundary_v4/source_snapshot/src/eyes'
    namespace = 'eyes_precision_before'
    package = types.ModuleType(namespace)
    package.__path__ = [str(snapshot), str(ROOT / 'src/eyes')]
    sys.modules[namespace] = package
    for path in snapshot.glob('*.py'):
        inputs.hashes[path.resolve()] = sha(path)
    rules = importlib.import_module(namespace + '.ocr_rules')
    evidence = importlib.import_module(namespace + '.evidence')
    personal = importlib.import_module(namespace + '.personalization')
    narration = importlib.import_module(namespace + '.narration')
    ingredient = importlib.import_module(namespace + '.ingredient_evidence')
    return rules, evidence, personal, narration, ingredient, snapshot


def infer(evidence, image_id, profile, observation=None, baseline=None):
    """Only OCR and optional saved model observation enter fact extraction."""
    include_rule_support = observation is not None
    if baseline is not None:
        rules, verifier, personal, narration, *_ = baseline
        observation = observation or rules.extract_ocr_observation(evidence).model_dump()
        verify = verifier.verify_with_rule_support if include_rule_support else verifier.check_observation
        verified = verify(observation, copy.deepcopy(evidence), image_id)
        output = personal.describe([verified], profile)
        output['source_mode'] = 'label'
        return narration.refine(output, profile, [{'image_id': image_id, 'observation': observation,
                                                   'ocr': evidence, 'verified': verified}])
    observation = observation or extract_ocr_observation(evidence).model_dump()
    return final_output(observation, copy.deepcopy(evidence), image_id, profile,
                        include_rule_support=include_rule_support)


def metric_tables(rows):
    return {method: aggregate([row['score'] for row in rows if row['method'] == method])
            for method in dict.fromkeys(row['method'] for row in rows)}


def output_changes(before, after):
    keys = ('allergen_results', 'sugar', 'net_quantity')
    return {key: {'before': before.get(key), 'after': after.get(key)}
            for key in keys if before.get(key) != after.get(key)}


def replay_eight(inputs, folder, baseline=None):
    protocol = inputs.read(folder / 'protocol.json')
    ledger = inputs.read(folder / 'provenance.json')
    for entry in ledger['files']:
        path = (folder / entry['export_path']).resolve()
        if not path.is_relative_to(folder.resolve()) or sha(path) != entry['sha256']:
            raise ValueError('Export integrity failure: ' + entry['export_path'])
        inputs.hashes[path] = entry['sha256']
    saved = inputs.read(folder / protocol['common_crop_predictions_path'])
    originals = inputs.read(folder / protocol['original_predictions_path'])
    expected = inputs.read(folder / protocol['expected_results_path'])
    cases = {case['id']: case for case in protocol['cases']}
    if len(cases) != 8 or len(saved) != 32 or {(r['id'], r['method']) for r in saved} != {
            (case, method) for case in cases for method in METHODS}:
        raise ValueError('Expected eight saved cases and four methods.')
    profile = Profile(**protocol['profile'])
    rows = []
    for prior in saved:
        case = cases[prior['id']]
        evidence = inputs.read(folder / case['shared_ocr_path'])
        evidence['detail_lines'] = [*evidence.get('detail_lines', []),
                                    *prior.get('crop_ocr', {}).get('lines', [])]
        # A/B/C/D mean their original shared/crop evidence selections here.
        # The original model transport outcome is retained separately below.
        output = infer(evidence, case['id'] + '-json-only', profile)
        score = score_alternatives(output, case['reference'], protocol['profile'])
        row = {'dataset': 'regions8', 'id': case['id'], 'method': prior['method'],
                     'output': output, 'score': score, 'before_score': prior['score'],
                     'changes': output_changes(prior['output'], output)}
        if baseline:
            before = infer(evidence, case['id'] + '-json-only', profile, baseline=baseline)
            row.update(before_precision_score=score_alternatives(before, case['reference'], protocol['profile']),
                       precision_changes=output_changes(before, output))
        rows.append(row)
    failures = [{'id': r['id'], 'method': r['method'], 'http_status': r.get('http_status'),
                 'error_type': r['error_type']} for r in originals if r.get('error_type')]
    return rows, {'historical_expected_results': expected,
                  'before': metric_tables([{'method': r['method'], 'score': r['before_score']} for r in rows]),
                  'before_precision': metric_tables([{'method': r['method'], 'score': r.get('before_precision_score', r['before_score'])} for r in rows]),
                  'after': metric_tables(rows), 'original_transport_failures_included': failures,
                  'all_eight_cases_in_every_denominator': True,
                  'limitations': protocol['limitations']}


def replay_ten(inputs, baseline=None):
    config = inputs.read(ROOT / 'experiments/label_ablation_20261202/20261202T133847943462Z/frozen_config.json')
    reference_path = ROOT / config['reference_path']
    references = inputs.read(reference_path)
    if sha(reference_path) != config['reference_sha256']:
        raise ValueError('Ten-case reference hash changed.')
    refs = {row['id']: row for row in references['rows']}
    historical = inputs.read(ROOT / 'experiments/postprocess_final_20261210/current_pair_guard/allergen_comparison.json')
    historical_claims = {row['id']: row['claims'] for row in historical['rows'] if row['variant'] == 'after'}
    profile = Profile(**config['profile'])
    rows = []
    for case in config['cases']:
        fact = inputs.read(ROOT / case['cache_path'])
        if sha(ROOT / case['cache_path']) != case['cache_sha256']:
            raise ValueError('Ten-case saved OCR hash changed.')
        for method, evidence in [('FULL_SAVED_OCR', fact['ocr']), ('BASE_SAVED_OCR', common_ocr(fact['ocr']))]:
            output = infer(evidence, case['id'] + '-json-only', profile)
            score = score_alternatives(output, refs[case['id']], config['profile'])
            claims = {r['allergen']: r['decision'] for r in output['allergen_results']}
            row = {'dataset': 'legacy10', 'id': case['id'], 'method': method,
                         'output': output, 'score': score,
                         'changes_from_historical_full_ocr': {
                             allergen: {'before': previous, 'after': claims.get(allergen, 'UNKNOWN')}
                             for allergen, previous in historical_claims[case['id']].items()
                             if previous != claims.get(allergen, 'UNKNOWN')}}
            if baseline:
                before = infer(evidence, case['id'] + '-json-only', profile, baseline=baseline)
                row.update(before_precision_score=score_alternatives(before, refs[case['id']], config['profile']),
                           precision_changes=output_changes(before, output))
            rows.append(row)
    return rows, {'historical_full_ocr_metrics': historical['summary'], 'after': metric_tables(rows),
                  'before_precision': metric_tables([{'method': r['method'], 'score': r.get('before_precision_score', r['score'])} for r in rows]),
                  'scope': 'Known ten development labels; full saved OCR and base-only saved OCR reported separately.'}


def replay_six(inputs, folder, baseline=None):
    source = ROOT / 'experiments/vlm_visual_contribution_20261210'
    protocol = inputs.read(source / 'run01/frozen_protocol.json')
    originals = inputs.read(source / 'run01/predictions.json')
    prior = inputs.read(source / 'replay_list_geometry_final_20261211/predictions.json')
    profile = Profile(**protocol['profile'])
    old = {(r['id'], r['method']): r for r in prior}
    rows = []
    for case in protocol['cases']:
        raw = inputs.read(source / f"run01/ocr/{case['id']}.json")
        evidence = inputs.read(folder / f"shared_ocr/{case['id']}.json")
        # The portable data contain the same OCR plus existing tile-edge flags.
        # Verify all OCR text, confidence, coordinates and passes are unchanged.
        strip_edges = lambda line: {k: v for k, v in line.items() if not k.startswith('partial_')}
        for field in ('lines', 'detail_lines', 'ingredient_lines', 'allergen_lines'):
            if [strip_edges(x) for x in raw.get(field, [])] != [strip_edges(x) for x in evidence.get(field, [])]:
                raise ValueError('Six-case shared OCR differs beyond saved boundary metadata.')
        for saved in [r for r in originals if r['id'] == case['id']]:
            observation = None
            if saved['method'] != 'A_RULES':
                response = saved['raw_response']
                text = ''.join(x.get('text', '') for x in response['candidates'][0]['content']['parts'] if not x.get('thought'))
                observation, _ = parse_observation(text)
            output = infer(evidence, case['id'] + '-json-only', profile, observation)
            score = score_alternatives(output, case['reference'], protocol['profile'])
            before = old[(case['id'], saved['method'])]
            row = {'dataset': 'shared6', 'id': case['id'], 'method': saved['method'],
                         'output': output, 'score': score, 'before_score': before['score'],
                         'changes': output_changes(before['output'], output)}
            if baseline:
                previous = infer(evidence, case['id'] + '-json-only', profile, observation, baseline)
                row.update(before_precision_score=score_alternatives(previous, case['reference'], protocol['profile']),
                           precision_changes=output_changes(previous, output))
            rows.append(row)
    return rows, {'before': metric_tables(prior), 'after': metric_tables(rows),
                  'before_precision': metric_tables([{'method': r['method'], 'score': r.get('before_precision_score', r['before_score'])} for r in rows]),
                  'scope': 'Same six exposed development labels, unchanged C/D responses and OCR; saved tile-edge metadata reused.'}


def compare(folder=DATA, include_local=False, paired_baseline=False):
    inputs = Inputs()
    baseline = load_baseline(inputs) if paired_baseline else None
    denied = AssertionError('Saved-JSON comparison forbids engines, model calls, credentials and product DB.')
    with patch('eyes.gemini.request_json', side_effect=denied), \
         patch('eyes.ocr._load_engine', side_effect=denied), \
         patch('eyes.ocr.read_image', side_effect=denied), \
         patch('eyes.ocr.read_regions', side_effect=denied), \
         patch('eyes.credentials.load_gemini_api_key', side_effect=denied), \
         patch('eyes.credentials.load_haccp_api_key', side_effect=denied):
        rows, eight = replay_eight(inputs, folder, baseline)
        datasets = {'regions8': eight}
        if include_local:
            ten_rows, datasets['legacy10'] = replay_ten(inputs, baseline)
            six_rows, datasets['shared6'] = replay_six(inputs, folder, baseline)
            rows += ten_rows + six_rows
    inputs.unchanged()
    return {'schema_version': 'eyes-label-precision-current-rules-v1',
            'created_at': datetime.now(timezone.utc).isoformat(),
            'rule_version': RULE_VERSION, 'ingredient_version': INGREDIENT_VERSION,
            'paired_baseline': {'enabled': bool(baseline),
                                'rule_version': baseline[0].VERSION if baseline else None,
                                'ingredient_version': baseline[4].VERSION if baseline else None,
                                'source_snapshot': str(baseline[5].relative_to(ROOT)) if baseline else None,
                                'note': 'Baseline modules use their frozen package, with unchanged current config/catalog/nutrition dependencies.'},
            'scope': 'Post-hoc regression on exposed development OCR; historical experiments and references remain unchanged.',
            'new_model_calls': 0, 'new_ocr_engine_calls': 0, 'images_read': 0,
            'credentials_read': False, 'product_or_user_database_read': False,
            'training_performed': False, 'independent_human_gold': False,
            'mapping_sources': MAPPING_SOURCES, 'datasets': datasets,
            'caveats': ['No independent accuracy, clinical safety, real-camera or model-superiority claim.',
                        'The eight-case original D/NH002 503 remains in the historical ledger and full denominator.',
                        'Six-case and eight-case cohorts overlap; do not pool them as independent examples.',
                        'References enter only scoring after each inference output has been produced.']}, rows, inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=DATA)
    parser.add_argument('--include-local-regressions', action='store_true')
    parser.add_argument('--paired-baseline', action='store_true', help='Compare the immutable pre-precision v5.3/v5.4 source snapshot, when present locally.')
    parser.add_argument('--output', type=Path, required=True, help='New result directory; existing directories are refused.')
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('Never overwrite an existing comparison directory.')
    result, rows, inputs = compare(args.data.resolve(), args.include_local_regressions, args.paired_baseline)
    args.output.mkdir(parents=True, exist_ok=False)
    sources = [*sorted((ROOT / 'src/eyes').glob('*.py')), Path(__file__).resolve(),
               ROOT / 'scripts/compare_vlm_visual_contribution.py', ROOT / 'scripts/label_ablation_metrics.py',
               ROOT / 'scripts/comparison_metrics.py', ROOT / 'scripts/rescore_adjudicated.py']
    hashes = {path.relative_to(ROOT).as_posix(): sha(path) for path in sources}
    for path in sources:
        target = args.output / 'source_snapshot' / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    for name, value in [('summary.json', result), ('predictions.json', rows), ('source_hashes.json', hashes),
                        ('input_hashes.json', {str(p.relative_to(ROOT)): h for p, h in inputs.hashes.items()})]:
        with (args.output / name).open('x', encoding='utf-8') as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
    print(json.dumps({'output': str(args.output), 'new_model_calls': 0, 'new_ocr_engine_calls': 0,
                      'datasets': {name: {method: {k: value[k] for k in (
                          'decision_correct', 'decision_total', 'known_sugar_recalled', 'known_sugar_total',
                          'unsupported_positive_decisions', 'sugar_unsupported_claims')}
                          for method, value in data['after'].items()} for name, data in result['datasets'].items()}},
                     ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
