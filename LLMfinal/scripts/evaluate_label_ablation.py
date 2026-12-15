"""Offline, same-base-OCR A/C replay. Never generates or updates a cache.

The ten known development images have nonblind AI-reviewed references. This
is a controlled retrospective diagnostic, not a new independent benchmark.
Fresh B/C experiments use the separate, explicitly bounded Free runner.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
from eyes import baselines
from eyes.budget import summary as budget_summary
from eyes.config import LOCAL, MODEL
from eyes.imaging import prepare_image
from eyes.label_ablation import METHODS, VERSION, common_ocr, digest_json, grounded_output, run_rules
from eyes.ocr import OCR_VERSION
from eyes.personalization import Profile
from eyes.schemas import ProductObservation
from label_ablation_metrics import aggregate, score


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def extraction_path(data):
    prompt = (ROOT / 'prompts/extract_product_v2.txt').read_text(encoding='utf-8')
    fingerprint = json.dumps({'model': MODEL, 'prompt': prompt,
                              'schema': ProductObservation.model_json_schema(), 'ocr': OCR_VERSION}, sort_keys=True).encode()
    return LOCAL / 'cache/extractions' / (hashlib.sha256(data + fingerprint).hexdigest() + '.json')


def paired_summary(rows, refs):
    by_key = {(row['id'], row['method']): row for row in rows}
    paired = [sid for sid in refs if all(by_key[sid, method]['status'] == 'complete'
                                        for method in (METHODS[0], METHODS[2]))]
    comparison = {method: aggregate([by_key[sid, method]['score'] for sid in paired])
                  for method in (METHODS[0], METHODS[2])}
    gains = {'A_more_positive_delivery': [], 'C_more_positive_delivery': [], 'equal_positive_delivery': []}
    for sid in paired:
        a = by_key[sid, METHODS[0]]['score']['known_positive_recalled']
        c = by_key[sid, METHODS[2]]['score']['known_positive_recalled']
        gains['A_more_positive_delivery' if a > c else 'C_more_positive_delivery' if c > a
              else 'equal_positive_delivery'].append(sid)
    return {'paired_ids': paired, 'paired_cases': len(paired), 'methods': comparison,
            'positive_delivery_pairs': gains}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    out = args.output or ROOT / 'experiments/label_ablation_20261202' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = out.resolve()
    if not out.is_relative_to((ROOT / 'experiments').resolve()):
        raise ValueError('Write experiment artifacts inside the project experiments directory.')
    reference_path = ROOT / 'data/annotations/assistant_visual_service_review_v1.json'
    reference = read(reference_path)
    assert reference['human_reviewed'] is False and reference['independent_human_gold'] is False
    refs = {row['id']: row for row in reference['rows']}
    manifest = read(ROOT / 'data/manifests/service_verification_v1.json')
    profile = Profile(**manifest['profile'])
    inputs = []
    immutable = {reference_path: sha(reference_path)}
    for row in reference['rows']:
        image_path = ROOT / row['image_path']
        assert sha(image_path) == row['image_sha256'], 'Reference image changed.'
        data, meta = prepare_image(image_path.read_bytes())
        cache_path = extraction_path(data)
        fact = read(cache_path)
        assert fact['image_meta']['sha256'] == meta['sha256']
        immutable[image_path] = sha(image_path)
        immutable[cache_path] = sha(cache_path)
        inputs.append({'id': row['id'], 'image_path': row['image_path'],
                       'image_sha256': row['image_sha256'], 'prepared_sha256': meta['sha256'],
                       'cache_path': cache_path.relative_to(ROOT).as_posix(),
                       'cache_sha256': sha(cache_path), 'ocr_sha256': digest_json(common_ocr(fact['ocr']))})
    source_hashes = {p.relative_to(ROOT).as_posix(): sha(p) for p in [*(ROOT / 'src/eyes').glob('*.py'), Path(__file__),
                     ROOT / 'scripts/comparison_metrics.py', ROOT / 'scripts/rescore_adjudicated.py',
                     ROOT / 'scripts/label_ablation_metrics.py']}
    frozen = {'version': VERSION, 'mode': 'known_development_cache_replay', 'methods': list(METHODS),
              'profile': profile.model_dump(), 'cases': inputs, 'source_hashes': source_hashes,
              'reference_path': reference_path.relative_to(ROOT).as_posix(), 'reference_sha256': sha(reference_path),
              'reference_type': 'AI_assistant_visual_review_nonblind', 'independent_human_gold': False,
              'ocr_policy': 'Original base lines only, identical A/C. No model-dependent detail/row OCR.',
              'db_access': False, 'fresh_inference': False,
              'model_hint_limit_characters': 16000,
              'timing_scope': 'Replay/postprocessing only; not model inference or end-to-end camera latency.'}
    out.mkdir(parents=True, exist_ok=False)
    save(out / 'frozen_config.json', frozen)
    before = budget_summary()
    rows = []
    deny = AssertionError('Offline ablation cannot call a model, OCR, or product DB.')
    with patch('eyes.gemini.request_json', side_effect=deny), patch('eyes.baselines.request_json', side_effect=deny), \
            patch('eyes.pipeline.extract_image', side_effect=deny), patch('eyes.ocr.read_image', side_effect=deny), \
            patch('eyes.product_db.lookup', side_effect=deny, create=True):
        for case in inputs:
            data = (ROOT / case['image_path']).read_bytes()
            fact = read(ROOT / case['cache_path'])
            evidence = common_ocr(fact['ocr'])
            for method in METHODS:
                started = time.perf_counter()
                try:
                    if method == METHODS[0]:
                        result = run_rules(evidence, fact['image_id'], profile)
                    elif method == METHODS[1]:
                        cached = baselines.run_baseline(data, 'B1', profile, max_output_tokens=4096, allow_generation=False)
                        result = {'output': cached['output'], 'model': cached['model'],
                                  'model_version': cached.get('model_version'), 'prompt_sha256': cached['prompt_sha256']}
                    else:
                        result = grounded_output(fact['observation'], evidence, fact['image_id'], profile)
                        result.update(model=fact['model'], model_version=fact.get('model_version'),
                                      prompt_sha256=fact.get('prompt_sha256'))
                    row = {'id': case['id'], 'method': method, 'status': 'complete', **result}
                    row['score'] = score(row['output'], refs[case['id']], profile.model_dump())
                except Exception as error:
                    row = {'id': case['id'], 'method': method, 'status': 'error', 'error_type': type(error).__name__}
                    row['score'] = score({'error': type(error).__name__}, refs[case['id']], profile.model_dump())
                row['replay_processing_seconds'] = round(time.perf_counter() - started, 6)
                row['physical_calls'] = 0
                rows.append(row)
            assert digest_json(evidence) == case['ocr_sha256'], 'A method mutated common evidence.'
            save(out / 'predictions.json', rows)
    after = budget_summary()
    unchanged = all(sha(p) == value for p, value in immutable.items())
    assert unchanged
    assert after['generation_attempts'] == before['generation_attempts']
    assert source_hashes == {name: sha(ROOT / name) for name in source_hashes}
    result = {'version': VERSION, 'cases': len(inputs), 'observations': len(rows),
              'new_model_api_calls': 0, 'new_ocr_calls': 0, 'source_cache_and_reference_unchanged': unchanged,
              'reference_type': frozen['reference_type'], 'independent_human_gold': False,
              'all_attempts': {method: aggregate([r['score'] for r in rows if r['method'] == method]) for method in METHODS},
              'primary_A_C': paired_summary(rows, refs),
              'caveats': ['Known development pictures and nonblind AI references; not a fresh or independent accuracy estimate.',
                          'Original base OCR only; unlike the previous production result, model-triggered detail OCR is excluded.',
                          'B uses a different direct prompt and personalization placement; only A/C isolate extraction changes.',
                          'UNKNOWN is not proof of absence; speech regex metrics are candidate flags requiring review.',
                          'Legacy unsupported_profile_claims counts all non-UNKNOWN state disagreements, including source-scoped nonappearance vs UNKNOWN; it is not a hallucination or unsafe-claim count. Use the separate positive-decision and state-policy columns.',
                          'Replay wall times must not be presented as fresh model or service speed.']}
    save(out / 'summary.json', result)
    save(ROOT / 'experiments/label_ablation_20261202/latest.json', {'directory': out.relative_to(ROOT).as_posix()})
    print(json.dumps({'directory': out.relative_to(ROOT).as_posix(), **result}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
