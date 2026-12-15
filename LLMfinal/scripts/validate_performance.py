"""Read-only, zero-generation local development performance benchmark.

Known public photos and previously generated VLM responses are reused. This
does not measure a fresh VLM, held-out accuracy, physical camera, or food safety.
References are opened only after every inference completes.
"""
import hashlib
import json
import math
import os
import platform
import re
import sys
import time
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
os.environ['EYES_OFFLINE_DEMO'] = '1'
os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK'] = 'True'

from eyes import verification, shopping, ocr, front_latin, runtime
from eyes.budget import summary
from eyes.config import MODEL
from eyes.personalization import Profile
from eyes.privacy import retention_scope
from verify_current_service import inference_one, compare, digest, dump
from rescore_assistant_visual import validate_review, uncertainty_sensitivity


def distribution(values):
    """Nearest-rank P95; heterogeneous cases, not independent repeated trials."""
    if not values:
        return {'n': 0}
    ordered = sorted(values)
    n = len(ordered)
    median = (ordered[(n - 1) // 2] + ordered[n // 2]) / 2
    return {'n': n, 'median_seconds': round(median, 4),
            'p95_seconds_nearest_rank': round(ordered[math.ceil(.95 * n) - 1], 4),
            'min_seconds': round(ordered[0], 4), 'max_seconds': round(ordered[-1], 4),
            'mean_seconds': round(sum(values) / n, 4)}


def cache_hashes():
    return {p.relative_to(ROOT / '.local/cache').as_posix(): digest(p)
            for p in sorted((ROOT / '.local/cache').rglob('*.json'))}


class EmptyOCRCache:
    """Route only OCR cache reads to an empty folder; use actual installed models."""
    def __init__(self, empty):
        self.empty = empty

    def __truediv__(self, value):
        if str(value).replace('\\', '/').startswith('cache/'):
            return self.empty / value
        return ROOT / '.local' / value


def front_case(case, profile, condition, repeat):
    started = time.perf_counter()
    try:
        output, facts = shopping.analyze((ROOT / case['path']).read_bytes(), profile,
                                         allow_generation=False)
        record = facts[-1].get('catalog_record') or {}
        found = record.get('id')
        candidates = [x['id'] for x in output.get('front_candidates', [])]
        expected = case['expected_id']
        abstain = case['must_abstain']
        decisions = output.get('allergen_results', [])
        return {'name': case['name'], 'split': case['split'], 'condition': condition,
                'repeat': repeat, 'expected_id': expected, 'must_abstain': abstain,
                'actual_id': found, 'candidate_ids': candidates,
                'source_mode': output['source_mode'], 'status': 'complete',
                'correct_auto': bool(found and found == expected and not abstain),
                'wrong_auto': bool(found and (found != expected or abstain)),
                'expected_in_candidates_or_auto': bool(not abstain and
                                                       (found == expected or expected in candidates)),
                'abstained': not bool(found),
                'unconfirmed_positive_claims': sum(x['decision'] in {'CONTAINS', 'MAY_CONTAIN'}
                                                  for x in decisions) if not found else 0,
                'ocr_cache_hit': facts[-1].get('ocr', {}).get('cache_hit'),
                'seconds': round(time.perf_counter() - started, 4)}
    except Exception as error:
        return {'name': case['name'], 'split': case['split'], 'condition': condition,
                'repeat': repeat, 'must_abstain': case['must_abstain'],
                'status': 'error', 'error_type': type(error).__name__,
                'seconds': round(time.perf_counter() - started, 4)}


def front_table(rows):
    result = {}
    for split in sorted({r['split'] for r in rows}):
        selected = [r for r in rows if r['split'] == split]
        completed = [r for r in selected if r['status'] == 'complete']
        positive = [r for r in selected if not r['must_abstain']]
        negative = [r for r in selected if r['must_abstain']]
        result[split] = {'cases': len(selected), 'completed': len(completed),
                        'positive_cases': len(positive), 'negative_cases': len(negative),
                        'correct_auto': sum(r.get('correct_auto', False) for r in selected),
                        'wrong_auto': sum(r.get('wrong_auto', False) for r in selected),
                        'expected_in_candidates_or_auto': sum(r.get('expected_in_candidates_or_auto', False)
                                                               for r in selected),
                        'correct_negative_abstention': sum(r.get('abstained', False) for r in negative),
                        'unconfirmed_positive_claims': sum(r.get('unconfirmed_positive_claims', 0) for r in selected),
                        'latency': distribution([r['seconds'] for r in completed])}
    return result


def main():
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    directory = ROOT / 'experiments/performance_20261128' / run_id
    directory.mkdir(parents=True, exist_ok=False)
    print('run=' + directory.relative_to(ROOT).as_posix(), flush=True)
    protocol = verification.protocol()
    dataset = json.loads((ROOT / 'experiments/front_auto_v2/dataset.json').read_text(encoding='utf-8'))
    for row in protocol['samples']:
        verification.image_path(row['id'])
    for case in dataset:
        assert digest(ROOT / case['path']) == case['image_sha256'], 'Front image changed'
    reference = ROOT / 'data/annotations/assistant_visual_service_review_v1.json'
    source_paths = [ROOT / 'app.py', Path(__file__),
                    *[p for folder in ['src/eyes', 'web', 'prompts', 'data/products']
                      for p in (ROOT / folder).rglob('*')
                      if p.is_file() and p.suffix in {'.py', '.js', '.css', '.html', '.json', '.txt'}],
                    *[ROOT / 'scripts' / name for name in ['verify_current_service.py',
                      'rescore_assistant_visual.py', 'comparison_metrics.py', 'rescore_adjudicated.py']],
                    ROOT / 'experiments/front_auto_v2/dataset.json', reference,
                    ROOT / 'data/manifests/service_verification_v1.json']
    source_paths = sorted(set(source_paths))
    before_hashes = {p.relative_to(ROOT).as_posix(): digest(p) for p in source_paths}
    before_cache = cache_hashes()
    before_budget = summary()['generation_attempts']
    frozen = {'build_id': runtime.build_fingerprint(), 'model': MODEL, 'ocr_version': ocr.OCR_VERSION,
              'python': platform.python_version(), 'os': platform.platform(),
              'processor': os.environ.get('PROCESSOR_IDENTIFIER', platform.processor()),
              'logical_cpu_count': os.cpu_count(), 'ocr_cpu_threads': 4,
              'source_hashes': before_hashes, 'protocol': protocol, 'front_dataset': dataset,
              'reference_sha256': digest(reference), 'budget_generation_attempts_before': before_budget,
              'max_new_api_calls': 0, 'persistence_enabled': False,
              'repetitions': {'front_cache_available': 2, 'front_empty_ocr_cache': 1},
              'p95_method': 'nearest rank; across these cases, descriptive only',
              'predeclared_slices': ['original front 8', 'extra source 4', 'synthetic positive 3',
                                     'synthetic negative 2', '10 labels x 3 methods'],
              'scope': 'Known public development photos; frozen VLM reuse, AI nonblind references. '
                       'No independent human/physical camera/fresh VLM/billing/speech listening validation.'}
    dump(directory / 'frozen_config.json', frozen)
    dump(directory / 'cache_manifest_before.json', before_cache)
    for p in source_paths:
        target = directory / 'source_snapshot' / p.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(p.read_bytes())
    rows, fronts, startup = [], [], {}
    deny = AssertionError('Performance validation forbids external generation and reference writes')
    with ExitStack() as stack:
        stack.enter_context(retention_scope(False))
        for name in ['eyes.gemini.request_json', 'eyes.baselines.request_json',
                     'eyes.pipeline.generate_observation', 'eyes.verification.save_review']:
            stack.enter_context(patch(name, side_effect=deny))
        profile = Profile(**protocol['profile'])
        for method in protocol['methods']:
            for sample in protocol['samples']:
                row = inference_one(sample, method, profile, False)
                rows.append(row)
                with (directory / 'predictions.jsonl').open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            print('labels ' + method + ': ' + str(Counter(r['status'] for r in rows if r['method'] == method)), flush=True)
        front_profile = Profile(allergens=['우유', '땅콩', '밀'], sugar_limit_g_per_100g=10)
        # No VLM path may run for front identity cases, even from saved responses.
        with patch('eyes.pipeline.extract_image', side_effect=deny):
            for repeat in [1, 2]:
                for index, case in enumerate(dataset):
                    row = front_case(case, front_profile, 'existing_ocr_cache', repeat)
                    fronts.append(row)
                print('front existing-cache repeat ' + str(repeat) + ' complete', flush=True)
            # Initialize both installed engines separately from warm CPU inference.
            for name, loader in [('korean', ocr._load_engine), ('english', front_latin._load)]:
                started = time.perf_counter()
                loader()
                startup[name + '_initialization_seconds'] = round(time.perf_counter() - started, 4)
            empty = EmptyOCRCache(directory / 'empty_ocr_cache')
            with patch.object(ocr, 'LOCAL', empty), patch.object(front_latin, 'LOCAL', empty):
                for index, case in enumerate(dataset):
                    row = front_case(case, front_profile, 'empty_ocr_cache_engines_warm', 1)
                    fronts.append(row)
                    dump(directory / 'front_results.json', fronts)
                    print('front CPU ' + str(index + 1) + '/' + str(len(dataset)) + ' ' +
                          row['status'] + ' ' + str(row['seconds']) + 's', flush=True)
    # References are opened only now, after all predictions and timing are frozen.
    review = json.loads(reference.read_text(encoding='utf-8'))
    refs = validate_review(review, protocol)
    compared = compare(rows, refs, protocol['profile'], protocol['methods'])
    relaxed, accepted = uncertainty_sensitivity(rows, refs)
    agreement_rows = []
    for row in rows:
        if row['status'] != 'complete':
            continue
        actual = {a['allergen']: a['decision'] for a in row['output'].get('allergen_results', [])}
        for allergen in protocol['profile']['allergens']:
            expected = refs[row['id']]['allergens'][allergen]
            if refs[row['id']]['allergen_scoreable'][allergen]:
                agreement_rows.append({'id': row['id'], 'method': row['method'], 'allergen': allergen,
                                       'expected': expected, 'actual': actual.get(allergen, 'UNKNOWN')})
    after_cache = cache_hashes()
    after_budget = summary()['generation_attempts']
    integrity = {'source_unchanged': before_hashes == {p.relative_to(ROOT).as_posix(): digest(p) for p in source_paths},
                 'cache_files_unchanged': before_cache == after_cache,
                 'new_api_attempts': after_budget - before_budget,
                 'cache_files_before': len(before_cache), 'cache_files_after': len(after_cache),
                 'budget_before': before_budget, 'budget_after': after_budget,
                 'empty_cache_json_writes': len(list((directory / 'empty_ocr_cache').rglob('*.json')))}
    metrics = {'run_id': run_id, 'build_id': frozen['build_id'], 'reference_type': 'AI_assistant_nonblind_known_photos',
               'independent_test': False, 'fresh_vlm_inferences': 0, 'physical_camera_cases': 0,
               'label_status_counts': {m: dict(Counter(r['status'] for r in rows if r['method'] == m)) for m in protocol['methods']},
               'label_comparison': compared,
               'label_uncertainty_sensitivity': compare(relaxed, refs, protocol['profile'], protocol['methods']),
               'sensitivity_posthoc_existing_cases': accepted,
               'label_cached_response_processing_latency': {m: distribution([r['wall_seconds_this_run']
                    for r in rows if r['method'] == m and r['status'] == 'complete']) for m in protocol['methods']},
               'front_accuracy_existing_cache_first_pass': front_table([r for r in fronts if r['condition'] == 'existing_ocr_cache' and r['repeat'] == 1]),
               'front_accuracy_fresh_cpu_ocr': front_table([r for r in fronts if r['condition'] == 'empty_ocr_cache_engines_warm']),
               'front_latency_by_condition': {c: distribution([r['seconds'] for r in fronts if r['condition'] == c and r['status'] == 'complete']) for c in sorted({r['condition'] for r in fronts})},
               'engine_initialization': startup, 'integrity': integrity,
               'important_limits': ['Counts are small, known development photos and not independent gold.',
                    'Repeated cases do not increase accuracy sample size.',
                    'Strict state mismatch is not proof of a hallucination: UNKNOWN and scoped nonappearance differ.',
                    'Unsafe-wording flags are regex candidates, not a clinical or human safety evaluation.',
                    'Cached label latency excludes a new network/model request; cold CPU latency excludes engine initialization.',
                    'Automatic DB confirmation and suggested candidates are separate outcomes.',
                    'No physical packaging, real speaker listening, screenreader, Android or fresh API latency tested.']}
    dump(directory / 'metrics.json', metrics)
    dump(directory / 'front_results.json', fronts)
    dump(directory / 'allergen_state_matrix.json', agreement_rows)
    dump(directory / 'cache_manifest_after.json', after_cache)
    valid = integrity['source_unchanged'] and integrity['cache_files_unchanged'] and integrity['new_api_attempts'] == 0 and integrity['empty_cache_json_writes'] == 0
    dump(ROOT / 'experiments/performance_20261128/latest.json', {'directory': directory.relative_to(ROOT).as_posix(), 'integrity_valid': valid})
    print(json.dumps({'directory': directory.relative_to(ROOT).as_posix(), 'integrity': integrity,
                      'paired_products': compared['paired_products'],
                      'front_latency': metrics['front_latency_by_condition']}, ensure_ascii=False), flush=True)
    if not valid:
        raise AssertionError('Benchmark integrity changed: inspect preserved run before using results')


if __name__ == '__main__':
    main()
