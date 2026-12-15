"""Replay paired front retrieval from 60 portable saved basic OCR observations.

No images, OCR engines, external models, credentials or user databases are used.
Source-paired expected IDs on exposed development photos are not independent
human image identity ground truth. This does not replay the multi-pass 37/60.
"""
import argparse
import ast
from contextlib import ExitStack
from datetime import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import sqlite3
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
DATA = ROOT / 'data/evaluation/front_candidates_20261215'
PROTOCOL_SHA256 = '2e909e8e8f465e1190d9b9b5223715f0424d61a423eaf5bc1efe220d22ed4be4'
HELPERS = ('norm', 'sizes', '_read_index', 'identity_index', 'informative')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inside(folder, relative):
    path = (folder / relative).resolve()
    require(path.is_relative_to(folder.resolve()), 'Replay paths must remain inside their declared directory.')
    return path


def helper_hashes(path):
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    return {node.name: hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
            for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in HELPERS}


def verify_inputs(folder):
    protocol_path = folder / 'protocol.json'
    require(sha(protocol_path) == PROTOCOL_SHA256, 'Front replay protocol hash mismatch.')
    protocol = read(protocol_path)
    require(protocol['schema_version'] == 'eyes-front-basic60-replay-v1', 'Unknown front replay schema.')
    require(protocol['inactive_product_ids'] == [], 'The public replay fixes inactive product IDs to an empty set.')
    for entry in protocol['files']:
        require(sha(inside(folder, entry['path'])) == entry['sha256'], 'Export hash mismatch: ' + entry['path'])
    manifest = read(inside(folder, protocol['baseline_manifest_path']))
    baseline_path = inside(folder, protocol['baseline_engine_path'])
    require(sha(baseline_path) == manifest['source_sha256'], 'Before engine source hash mismatch.')
    for relative, digest in {**manifest['shared_dependency_sha256'], **manifest['public_data_sha256']}.items():
        require(sha(inside(ROOT, relative)) == digest, 'Pinned source/data hash mismatch: ' + relative)
    current_path = ROOT / 'src/eyes/front_lookup.py'
    require(sha(current_path) == manifest['current_lookup_sha256'], 'Current lookup source hash mismatch.')
    require(helper_hashes(baseline_path) == helper_hashes(current_path) == manifest['shared_front_helper_ast_sha256'],
            'A front helper shared by the before/current dependencies changed.')
    return protocol, manifest


def load_before(path):
    name = 'eyes._front_before_20261215'
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def public_products(product_db, inactive):
    """Read exactly the two public structured catalogs; never load local review/admin storage."""
    records = [*read(ROOT / 'data/products/catalog.json'), *read(ROOT / 'data/products/haccp_verified.json')]
    products = [product_db.Product.model_validate(record) for record in records if record['reviewed']]
    require(len({product.id for product in products}) == len(products), 'Duplicate public product ID.')
    return [product for product in products if product.id not in inactive]


def score_match(match, expected):
    actual = (match.get('product') or {}).get('id')
    candidates = [candidate['id'] for candidate in match.get('front_candidates', [])]
    return {'actual_id': actual, 'candidate_ids': candidates, 'included': actual == expected or expected in candidates,
            'correct_auto': actual == expected, 'wrong_auto': bool(actual and actual != expected)}


def reproduce(folder=DATA):
    folder = folder.resolve()
    protocol, manifest = verify_inputs(folder)
    observations = read(folder / 'observations.json')['cases']
    references = read(folder / 'references.json')
    expected = read(folder / 'expected_results.json')
    require(references['independent_human_reviewed'] is False and references['all_cases_exposed_to_development'] is True,
            'Exposed source-pair reference provenance must be preserved.')
    references = {row['index']: row for row in references['cases']}
    require(len(observations) == len(references) == len(expected['rows']) == 60 and
            {row['index'] for row in observations} == set(range(60)), 'Expected sixty unique saved OCR cases.')
    at = datetime.fromisoformat(protocol['catalog_evaluation_at_utc'])
    rows = []

    def denied(*args, **kwargs):
        raise AssertionError('This saved-basic-OCR replay forbids network, models, engines, credentials and user databases.')

    with ExitStack() as stack:
        for target in ('socket.create_connection', 'sqlite3.connect'):
            stack.enter_context(patch(target, side_effect=denied))
        stack.enter_context(patch.object(socket.socket, 'connect', denied))
        stack.enter_context(patch.object(socket.socket, 'connect_ex', denied))
        from eyes import front_lookup, product_db
        for target in ('eyes.ocr._load_engine', 'eyes.ocr.read_image', 'eyes.front_latin._load',
                       'eyes.gemini.request_json', 'eyes.credentials.load_gemini_api_key',
                       'eyes.credentials.load_haccp_api_key'):
            stack.enter_context(patch(target, side_effect=denied))
        stack.enter_context(patch.object(product_db, 'load_products', side_effect=denied))
        products = public_products(product_db, set(protocol['inactive_product_ids']))
        require(len(products) == protocol['catalog_products'] == 605, 'Expected the fixed 605 public reviewed products.')
        before = load_before(inside(folder, protocol['baseline_engine_path']))
        current_suggest = front_lookup.suggest
        for saved in observations:
            observation = product_db.identity(saved['ocr'])
            matches = {}
            for phase, implementation in (('before', before.suggest), ('after', current_suggest)):
                with patch.object(front_lookup, 'suggest', implementation):
                    matches[phase] = product_db.lookup(observation, products, now=at)
            # Expected IDs enter scoring only after both lookup calls finish.
            reference = references[saved['index']]
            phases = {phase: score_match(match, reference['source_expected_id']) for phase, match in matches.items()}
            phases['after']['early_candidate_ready'] = front_lookup.early_candidate_ready(observation, matches['after'], products)
            prior = expected['rows'][saved['index']]
            require(prior['expected_id'] == reference['source_expected_id'] and phases == prior['phases'],
                    'Paired output changed at saved basic OCR case ' + str(saved['index']))
            rows.append({'index': saved['index'], 'name': reference['name'],
                         'source_expected_id': reference['source_expected_id'], 'phases': phases})

    methods = {phase: {key: sum(bool(row['phases'][phase][key]) for row in rows)
                       for key in ('included', 'correct_auto', 'wrong_auto')} for phase in ('before', 'after')}
    quick = sum(row['phases']['after']['early_candidate_ready'] for row in rows)
    require(methods == expected['methods'] and quick == expected['quick_eligible'], 'Expected front summary changed.')
    verify_inputs(folder)
    return {'schema_version': protocol['schema_version'], 'status': 'passed', 'version': 'paired_basic60_20261215',
            'scope': protocol['scope'], 'cases': len(rows), 'catalog_products': len(products),
            'catalog_evaluation_at_utc': protocol['catalog_evaluation_at_utc'],
            'inactive_product_ids': [], 'local_admin_or_reviewed_catalog_read': False,
            'new_ocr_calls': 0, 'new_model_api_calls': 0, 'new_network_calls': 0, 'images_read': 0, 'credentials_read': False,
            'independent_human_reviewed': False, 'all_cases_exposed_to_development': True,
            'source_pairing_is_not_image_visible_ground_truth': True,
            'methods': methods, 'quick_eligible': quick,
            'engine': {'baseline_source_sha256': manifest['source_sha256'],
                       'current_lookup_sha256': manifest['current_lookup_sha256'],
                       'shared_dependency_sha256': manifest['shared_dependency_sha256'],
                       'public_data_sha256': manifest['public_data_sha256']},
            'export_protocol_sha256': PROTOCOL_SHA256, 'rows': rows, 'limitations': protocol['limitations']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=DATA, help='Portable exported saved-basic-OCR directory.')
    parser.add_argument('--output', type=Path, help='Optional new report; existing files are never overwritten.')
    options = parser.parse_args()
    result = reproduce(options.data)
    payload = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if options.output:
        options.output.parent.mkdir(parents=True, exist_ok=True)
        with options.output.open('x', encoding='utf-8') as handle:
            handle.write(payload)
    print(payload, end='')


if __name__ == '__main__':
    main()
