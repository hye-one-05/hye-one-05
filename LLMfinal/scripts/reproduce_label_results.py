"""Recompute versioned eight-image development results from portable saved JSON.

No image, OCR model, Gemini key, account database, or local runtime is read.
This is a replay of saved observations, not fresh model inference or training.
The default frozen engine reproduces the historical submission. Use
--version current explicitly to check the December 15 precision changes.
"""
import argparse
import copy
import hashlib
import importlib
import json
from pathlib import Path
import socket
import sys
import types
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

from compare_vlm_visual_contribution import score_alternatives
from label_ablation_metrics import aggregate
DATA = ROOT / 'data/evaluation/label_regions_20261211'
METHODS = ('A_SHARED', 'B_LOCAL_CROPS', 'C_IMAGE_REGIONS', 'D_TEXT_REGIONS')
FROZEN_ENGINE = 'engines/frozen_20261215'
FROZEN_MANIFEST_SHA256 = 'ec14c2ab73a08ca6900249229e091d255cd0abb92790f22f93039006ad5a93ec'
CURRENT_EXPECTED = 'engines/current_20261215_expected.json'
ENGINE_MODULES = ('ocr_rules', 'evidence', 'ingredient_evidence', 'personalization', 'narration',
                  'schemas', 'config', 'catalog_allergy', 'nutrition')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def data_path(folder, relative):
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError('Replay data paths must stay inside the exported dataset.')
    return path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_engine(folder, version):
    require(version in ('frozen', 'current'), 'Unknown engine version.')
    if version == 'frozen':
        source = data_path(folder, FROZEN_ENGINE)
        manifest_path = source / 'manifest.json'
        digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        require(digest == FROZEN_MANIFEST_SHA256, 'Frozen engine manifest hash mismatch.')
        manifest = read(manifest_path)
        entries = manifest['files']
        require({entry['path'] for entry in entries} == {name + '.py' for name in ENGINE_MODULES},
                'Frozen engine dependency set changed.')
        hashes = {}
        for entry in entries:
            path = data_path(source, entry['path'])
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            require(actual == entry['sha256'], 'Frozen engine source hash mismatch: ' + entry['path'])
            hashes[FROZEN_ENGINE + '/' + entry['path']] = actual
        namespace = '_eyes_label_frozen_20261215'
        for name in list(sys.modules):
            if name == namespace or name.startswith(namespace + '.'):
                del sys.modules[name]
        package = types.ModuleType(namespace)
        # No current-src fallback: all inference dependencies live in the snapshot.
        package.__path__ = [str(source)]
        sys.modules[namespace] = package
        metadata = {'version': 'frozen', 'engine_id': manifest['engine_version'],
                    'snapshot_manifest_sha256': digest, 'source_sha256': hashes}
    else:
        namespace = 'eyes'
        metadata = {'version': 'current', 'engine_id': 'current_20261215',
                    'source_sha256': {f'src/eyes/{name}.py': hashlib.sha256(
                        (ROOT / 'src/eyes' / (name + '.py')).read_bytes()).hexdigest()
                        for name in ENGINE_MODULES}}
    modules = {name: importlib.import_module(namespace + '.' + name)
               for name in ('ocr_rules', 'evidence', 'personalization', 'narration', 'ingredient_evidence')}
    metadata.update(ocr_rules_version=modules['ocr_rules'].VERSION,
                    ingredient_evidence_version=modules['ingredient_evidence'].VERSION)
    return modules, metadata


def infer(modules, evidence, image_id, profile):
    observation = modules['ocr_rules'].extract_ocr_observation(evidence).model_dump()
    verified = modules['evidence'].check_observation(observation, copy.deepcopy(evidence), image_id)
    output = modules['personalization'].describe([verified], profile)
    output['source_mode'] = 'label'
    return modules['narration'].refine(output, profile, [{'image_id': image_id, 'observation': observation,
                                                       'ocr': evidence, 'verified': verified}])


def reproduce(folder=DATA, version='frozen'):
    folder = folder.resolve()
    protocol = read(folder / 'protocol.json')
    require(protocol['schema_version'] == 'eyes-label-results-replay-v1', 'Unknown replay schema.')
    ledger = read(folder / 'provenance.json')
    for entry in ledger['files']:
        path = data_path(folder, entry['export_path'])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(digest == entry['sha256'], 'Export hash mismatch: ' + entry['export_path'])

    originals = read(data_path(folder, protocol['original_predictions_path']))
    saved = read(data_path(folder, protocol['common_crop_predictions_path']))
    historical_expected = read(data_path(folder, protocol['expected_results_path']))
    if version == 'current':
        current_expected = read(data_path(folder, CURRENT_EXPECTED))
        require(current_expected['engine_id'] == 'current_20261215', 'Unknown current result version.')
        expected = current_expected['methods']
    else:
        expected = historical_expected
    references = read(data_path(folder, protocol['references_path']))
    require(references['independent_human_gold'] is False, 'AI reference provenance is required.')
    cases = {case['id']: case for case in protocol['cases']}
    require(len(cases) == 8 and len(saved) == 32, 'Expected eight cases and four methods.')
    pairs = {(row['id'], row['method']) for row in saved}
    require(pairs == {(case, method) for case in cases for method in METHODS}, 'Missing or duplicate method case.')
    modules, engine = load_engine(folder, version)
    if version == 'current':
        require(engine['ocr_rules_version'] == current_expected['ocr_rules_version'] and
                engine['ingredient_evidence_version'] == current_expected['ingredient_evidence_version'],
                'Current engine version differs from the versioned expected results.')
    profile = modules['personalization'].Profile(**protocol['profile'])
    rows = []
    forbidden = AssertionError('This saved-JSON replay cannot call Gemini or an OCR engine.')
    with patch.object(socket.socket, 'connect', side_effect=forbidden), \
         patch('eyes.gemini.request_json', side_effect=forbidden), \
         patch('eyes.ocr._load_engine', side_effect=forbidden), \
         patch('eyes.ocr.read_image', side_effect=forbidden), \
         patch('eyes.ocr.read_regions', side_effect=forbidden), \
         patch('eyes.credentials.load_gemini_api_key', side_effect=forbidden), \
         patch('eyes.credentials.load_haccp_api_key', side_effect=forbidden):
        for prior in saved:
            case = cases[prior['id']]
            evidence = read(data_path(folder, case['shared_ocr_path']))
            evidence['detail_lines'] = [*evidence.get('detail_lines', []),
                                        *prior.get('crop_ocr', {}).get('lines', [])]
            # A stable replay identifier links evidence without opening the image.
            output = infer(modules, evidence, case['id'] + '-json-only', profile)
            score = score_alternatives(output, case['reference'], protocol['profile'])
            if version == 'frozen':
                require(output['allergen_results'] == prior['output']['allergen_results'],
                        'Frozen allergen output changed: ' + case['id'] + '/' + prior['method'])
                require(score == prior['score'], 'Frozen saved score changed: ' + case['id'] + '/' + prior['method'])
            rows.append({'id': case['id'], 'method': prior['method'], 'score': score})

    results = {method: aggregate([row['score'] for row in rows if row['method'] == method])
               for method in METHODS}
    for method in METHODS:
        for key, value in expected[method].items():
            require(results[method][key] == value, 'Expected result changed: ' + method + '/' + key)
    failures = [{'id': row['id'], 'method': row['method'], 'http_status': row.get('http_status'),
                 'error_type': row.get('error_type')} for row in originals if row.get('error_type')]
    require(len(failures) == 1 and failures[0]['http_status'] == 503, 'Original 503 failure must remain included.')
    require(all(results[method]['cases'] == 8 and results[method]['decision_total'] == 40
                for method in METHODS), 'Failed requests must stay in the full denominator.')
    limitations = list(protocol['limitations'])
    if version == 'current':
        limitations = [text for text in limitations if 'sugar is 3/8' not in text]
        limitations.append('Changed rules are checked on the same exposed development data: this is not independent accuracy, new OCR/VLM inference or fresh-photo latency.')
    return {'schema_version': protocol['schema_version'], 'status': 'passed',
            'reproduction_version': version, 'engine': engine,
            'scoring_source_sha256': {f'scripts/{name}.py': hashlib.sha256(
                (ROOT / 'scripts' / (name + '.py')).read_bytes()).hexdigest()
                for name in ('compare_vlm_visual_contribution', 'label_ablation_metrics',
                             'comparison_metrics', 'rescore_adjudicated')},
            'scope': 'Saved OCR and crop observations with the explicitly identified rule engine, evidence verification and shared scoring; no new image inference.',
            'training_performed': False, 'new_model_calls': 0, 'new_ocr_engine_calls': 0,
            'images_read': 0, 'credentials_read': False, 'independent_human_gold': False,
            'all_eight_images_exposed_to_development': True, 'all_forty_allergy_references_positive': True,
            'original_transport_failures_included': failures, 'methods': results,
            'historical_expected_results': historical_expected,
            'historical_limitations': protocol['limitations'], 'limitations': limitations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=DATA, help='Portable exported JSON dataset directory.')
    parser.add_argument('--version', choices=('frozen', 'current'), default='frozen',
                        help='frozen reproduces the historical submission; current checks the versioned December 15 changes.')
    parser.add_argument('--output', type=Path, help='Optional new report path; existing files are never overwritten.')
    args = parser.parse_args()
    result = reproduce(args.data, args.version)
    payload = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as handle:
            handle.write(payload)
    print(payload, end='')


if __name__ == '__main__':
    main()
