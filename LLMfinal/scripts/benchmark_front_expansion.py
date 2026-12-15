"""Bounded zero-generation OCR/DB benchmark on a preselected public-photo split."""
import argparse
from contextlib import ExitStack
import ctypes
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'experiments/front_development_20261201'
DATA = ROOT / 'experiments/front_evaluation_20261201_v2'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=['before', 'after'], required=True)
    parser.add_argument('--split', choices=['new_development', 'frozen_evaluation'], default='new_development')
    parser.add_argument('--repeats', type=int, choices=[1, 2], default=1)
    args = parser.parse_args()
    snapshot = REPORT / 'baseline_source'
    if not snapshot.exists():
        shutil.copytree(ROOT / 'src', snapshot / 'src', ignore=shutil.ignore_patterns('__pycache__'))
        save(snapshot / 'manifest.json', {str(p.relative_to(snapshot)): sha(p) for p in (snapshot / 'src').rglob('*.py')})
    source = snapshot / 'src' if args.phase == 'before' else ROOT / 'src'
    os.environ['EYES_OFFLINE_DEMO'] = '1'
    os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK'] = 'True'
    sys.path[:0] = [str(source), str(ROOT / 'scripts')]
    from eyes import config
    config.ROOT = ROOT
    config.LOCAL = ROOT / '.local'
    from eyes import shopping, ocr, front_latin, ingredient_rows
    from eyes.budget import summary as budget_summary
    from eyes.personalization import Profile
    from eyes.privacy import retention_scope
    from validate_performance import EmptyOCRCache, distribution, front_case, cache_hashes
    from PIL import Image, ImageDraw
    import numpy as np

    data = read(DATA / 'dataset.json')
    reviews = {r['product_id']: r for r in read(DATA / 'assistant_source_pair_review.json')['reviews']}
    selected = [c for c in data['cases'] if c['split'] == args.split and reviews[c['product_id']]['eligible_for_source_paired_probe']]
    directory = REPORT / (args.split + '_' + args.phase)
    directory.mkdir(parents=True, exist_ok=False)
    for c in selected:
        assert sha(ROOT / c['path']) == c['image_sha256']
    files = [*(source / 'eyes').glob('*.py'), *(ROOT / 'data/products').glob('*.json')]
    hashes = {str(p.relative_to(ROOT)): sha(p) for p in files}
    cache_before = cache_hashes()
    budget_before = budget_summary()['generation_attempts']
    save(directory / 'frozen_config.json', {'phase': args.phase, 'split': args.split, 'repeats': args.repeats,
         'dataset_sha256': sha(DATA / 'dataset.json'), 'review_sha256': sha(DATA / 'assistant_source_pair_review.json'),
         'code_data_hashes': hashes, 'profile': {'allergens': ['우유', '땅콩', '밀']},
         'python': platform.python_version(), 'platform': platform.platform(), 'cpu_threads': 4,
         'inference_inputs': 'Image bytes and the same virtual profile only; no expected IDs/names/review text.',
         'cache_condition': 'All OCR caches bypassed. Model initialization and synthetic warmup recorded separately.',
         'review_scope': 'Source-paired provisional expectations, assistant visual review; quantities not fully verified. '
                         'Not independently human labelled or physical-camera accuracy. Do not tune on frozen_evaluation.',
         'generation_allowed': False, 'selected': selected})
    initialization = {}
    for name, load in [('korean', ocr._load_engine), ('english', front_latin._load),
                       ('korean_recognizer', ingredient_rows._load_recognizer)]:
        start = time.perf_counter()
        engine = load()
        initialization[name] = round(time.perf_counter() - start, 4)
        if name == 'korean':
            warm = Image.new('RGB', (400, 220), 'white')
            ImageDraw.Draw(warm).text((40, 90), 'EYES TEST 2026', fill='black')
            list(engine.predict(np.asarray(warm)[:, :, ::-1]))
        else:
            list(engine.predict([np.full((48, 160, 3), 255, dtype='uint8')], batch_size=1))
    save(directory / 'initialization.json', initialization)
    rows = []
    deny = AssertionError('Zero-generation benchmark: no model calls or extraction fallback')
    with ExitStack() as stack:
        stack.enter_context(retention_scope(False))
        for name in ['eyes.gemini.request_json', 'eyes.baselines.request_json', 'eyes.pipeline.generate_observation',
                     'eyes.pipeline.extract_image']:
            stack.enter_context(patch(name, side_effect=deny))
        for repeat in range(args.repeats):
            for index, item in enumerate(selected):
                trace = []
                def wrap(name, fn):
                    def run(*a, **kw):
                        start = time.perf_counter()
                        result = fn(*a, **kw)
                        trace.append({'step': name, 'seconds': round(time.perf_counter() - start, 4),
                                      'lines': result.get('lines', []), 'detailed': kw.get('detailed', False),
                                      'recognition_windows': result.get('recognition_windows')})
                        return result
                    return run
                with ExitStack() as local:
                    empty = EmptyOCRCache(directory / 'empty_cache')
                    local.enter_context(patch.object(ocr, 'LOCAL', empty))
                    local.enter_context(patch.object(front_latin, 'LOCAL', empty))
                    for name in ['read_image', 'read_front_image', 'read_front_quantities', 'read_front_detail', 'read_front_brand_region']:
                        if hasattr(shopping, name):
                            local.enter_context(patch.object(shopping, name, wrap(name, getattr(shopping, name))))
                        elif hasattr(ocr, name):
                            local.enter_context(patch.object(ocr, name, wrap(name, getattr(ocr, name))))
                    case = {'name': item['name'], 'expected_id': item['product_id'], 'path': item['path'],
                            'split': args.split, 'must_abstain': False}
                    cpu = time.process_time()
                    started = datetime.now(timezone.utc).isoformat()
                    row = front_case(case, Profile(allergens=['우유', '땅콩', '밀']), 'uncached', repeat + 1)
                    row.update(trace=trace, process_cpu_seconds=round(time.process_time() - cpu, 4),
                               started_at_utc=started, product_id=item['product_id'], category=item['category'])
                rows.append(row)
                save(directory / 'rows.json', rows)
                print(json.dumps({'completed': len(rows), 'total': len(selected) * args.repeats,
                                  'name': row['name'], 'seconds': row['seconds'], 'status': row['status'],
                                  'auto': row.get('correct_auto'), 'wrong_auto': row.get('wrong_auto'),
                                  'candidate_or_auto': row.get('expected_in_candidates_or_auto')}, ensure_ascii=False), flush=True)
    integrity = {'code_data_unchanged': hashes == {str(p.relative_to(ROOT)): sha(p) for p in files},
                 'existing_cache_unchanged': cache_before == cache_hashes(),
                 'new_model_api_calls': budget_summary()['generation_attempts'] - budget_before}
    metrics = {'phase': args.phase, 'split': args.split, 'unique_products': len(selected), 'observations': len(rows),
               'completed': sum(r['status'] == 'complete' for r in rows),
               'source_expected_correct_auto': sum(r.get('correct_auto', False) for r in rows),
               'source_expected_wrong_auto': sum(r.get('wrong_auto', False) for r in rows),
               'source_expected_candidate_or_auto': sum(r.get('expected_in_candidates_or_auto', False) for r in rows),
               'latency_including_errors': distribution([r['seconds'] for r in rows]), 'integrity': integrity,
               'scope': 'Provisional source-paired public-photo OCR/DB benchmark; no new VLM, human-gold or physical-camera accuracy claim.'}
    save(directory / 'metrics.json', metrics)
    assert integrity['code_data_unchanged'] and integrity['existing_cache_unchanged'] and integrity['new_model_api_calls'] == 0
    print(json.dumps(metrics, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    kernel = ctypes.windll.kernel32 if os.name == 'nt' else None
    if kernel:
        kernel.SetThreadExecutionState(0x80000001)
    try:
        main()
    finally:
        if kernel:
            kernel.SetThreadExecutionState(0x80000000)
