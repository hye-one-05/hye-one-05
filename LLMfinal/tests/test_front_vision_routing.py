"""Real shopping/API routing for model suggestions without camera/network use."""
import copy
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes import front_vision as vision, product_db, shopping
from eyes.budget import BudgetError
from eyes.gemini import GeminiError
from eyes.personalization import Profile
from eyes.privacy import _persistent
import app as api


def photo():
    stream = io.BytesIO()
    Image.new('RGB', (240, 180), '#e9ce43').save(stream, 'PNG')
    return stream.getvalue()


def ocr(*texts):
    return {'engine': 'routing-test', 'cache_hit': True, 'lines': [
        {'id': f'L{i}', 'text': text, 'confidence': .99,
         'polygon': [[10, 15+i*35], [170, 15+i*35], [170, 40+i*35], [10, 40+i*35]]}
        for i, text in enumerate(texts)]}


def field(value):
    return {'status': 'visible' if value is not None else 'not_visible', 'value': value, 'evidence_text': value}


def visual_observation(**extra):
    return {'product_name': field('오징어땅콩'), 'brand': field('오리온'), 'flavour': field(None),
            'net_quantity': field('98g'), 'package_type': 'food_package', 'multiple_products': False,
            'foreign_market': False, **extra}


def visual_fact(**extra):
    return {'observation': visual_observation(**extra), 'model': 'test-front-model',
            'cache_hit': False, 'physical_calls': 1, 'latency_seconds': .01}


def miss():
    return {'status': 'not_found', 'product': None, 'candidates': [], 'method': None,
            'resolution': 'recognition_failed'}


class FrontVisionRoutingTests(unittest.TestCase):
    def setUp(self):
        self.product = next(p for p in product_db.load_products()
                            if p.name=='오징어땅콩' and p.match_policy=='name_brand_quantity_or_barcode')
        self.product.source.retrieved_at = datetime.now(timezone.utc)
        self.products = [self.product]

    @contextmanager
    def local_camera(self, *, detailed=None, lookup=None):
        base = ocr('글자조각', '그림조각')
        def read(data, detailed=False, **kwargs):
            if detailed:
                if detail_reading is None:
                    raise AssertionError('No four-tile OCR after a useful VLM suggestion')
                return copy.deepcopy(detail_reading)
            return copy.deepcopy(base)
        detail_reading = detailed
        with ExitStack() as stack:
            stack.enter_context(patch.object(shopping, 'read_image', side_effect=read))
            stack.enter_context(patch.object(shopping, 'read_front_image', return_value=ocr()))
            stack.enter_context(patch.object(shopping, 'read_front_quantities', return_value=ocr()))
            stack.enter_context(patch.object(shopping, 'read_front_brand_region', return_value={**ocr(), 'attempted': False}))
            stack.enter_context(patch.object(shopping, 'decode_barcodes', return_value=[]))
            stack.enter_context(patch.object(product_db, 'load_products', return_value=self.products))
            stack.enter_context(patch('eyes.front_orientation.read_rotation', side_effect=AssertionError('No rotation needed')))
            stack.enter_context(patch('eyes.pipeline.extract_image', side_effect=AssertionError('No second label-model call')))
            if lookup is not None:
                stack.enter_context(patch.object(product_db, 'lookup', side_effect=lookup))
            yield base

    def test_default_context_and_single_ocr_candidate_do_not_call_visual_model(self):
        base = ocr('상품이름')
        with patch.object(vision, 'extract_front', side_effect=AssertionError('No front model')):
            match = miss()
            result, info = shopping.visual_front_candidates(photo(), base, match, self.products, allow_generation=True)
            self.assertIs(result, match)
            self.assertIsNone(info)
            with vision.request_scope(True):
                match['front_candidates'] = [{'id': self.product.id}]
                result, info = shopping.visual_front_candidates(photo(), base, match, self.products, allow_generation=True)
                self.assertIsNone(info)
        self.assertFalse(vision.enabled_for_request())

    def test_labels_conflicts_stale_and_matched_routes_do_not_call_front_model(self):
        with vision.request_scope(True), patch.object(vision, 'extract_front', side_effect=AssertionError('No front model')):
            for status in ['conflict', 'stale', 'unavailable']:
                match = {**miss(), 'status': status}
                self.assertIsNone(shopping.visual_front_candidates(photo(), ocr('前面'), match, self.products, allow_generation=True)[1])
            self.assertIsNone(shopping.visual_front_candidates(photo(), ocr('원재료명'), miss(), self.products, allow_generation=True)[1])
            self.assertIsNone(shopping.visual_front_candidates(photo(), ocr('제품'), {**miss(), 'product': {'id':'one'}}, self.products, allow_generation=True)[1])

    def test_full_route_visual_candidate_does_not_change_ocr_or_supply_food_facts(self):
        with self.local_camera(lookup=lambda *a, **kw: miss()) as original, vision.request_scope(True), patch.object(vision, 'extract_front', return_value=visual_fact()) as extract:
            result, facts = shopping.analyze(photo(), Profile(allergens=['우유']), allow_generation=True)
        extract.assert_called_once()
        self.assertIsNone(facts[0]['catalog_record'])
        self.assertEqual(facts[0]['ocr']['lines'], original['lines'])
        self.assertEqual(result['evidence'], [])
        self.assertEqual(result['allergen_results'], [{'allergen': '우유', 'decision': 'UNKNOWN'}])
        self.assertEqual(result['front_candidates'][0]['candidate_source'], 'vlm_front')
        self.assertEqual(result['identity_model'], 'test-front-model')
        with patch.object(product_db, 'load_products', return_value=self.products):
            selected, selected_facts = shopping.confirm_front(facts, self.product.id, Profile(allergens=['우유']))
        self.assertEqual(selected['identity_confirmation'], 'user_confirmed_front_candidate')
        self.assertIsNotNone(selected_facts[0]['catalog_record'])

    def test_helper_merges_existing_candidates_without_mutating_inputs(self):
        original = {**miss(), 'front_candidates': [{'id':'old-one','name':'기존후보1'}, {'id':'old-two','name':'기존후보2'}]}
        snapshot = copy.deepcopy(original)
        reading = ocr('글자')
        with vision.request_scope(True), patch.object(vision, 'extract_front', return_value=visual_fact()):
            match, info = shopping.visual_front_candidates(photo(), reading, original, self.products, allow_generation=True)
        self.assertEqual(original, snapshot)
        self.assertEqual(len(match['front_candidates']), 3)
        self.assertEqual(match['front_candidates'][0]['candidate_source'], 'vlm_front')
        self.assertEqual(info['status'], 'complete')

    def test_quota_and_budget_failure_keep_ocr_without_second_model_on_same_photo(self):
        for error in [GeminiError(429, 'quota'), GeminiError(503, 'busy'), BudgetError('cap')]:
            with self.subTest(kind=type(error).__name__), self.local_camera(detailed=ocr('원재료명')):
                with vision.request_scope(True), patch.object(vision, 'extract_front', side_effect=error) as extract:
                    result, facts = shopping.analyze(photo(), Profile(allergens=['우유']), allow_generation=True)
                self.assertEqual(extract.call_count, 1)
                self.assertEqual(result['front_vision']['status'], 'unavailable')
                self.assertEqual(result['allergen_results'][0]['decision'], 'UNKNOWN')
                self.assertIsNone(facts[0]['catalog_record'])

    def test_model_abstention_signals_prevent_later_automatic_identity(self):
        detail = ocr('오리온', self.product.name, self.product.quantity)
        for signal in [{'multiple_products': True}, {'foreign_market': True}, {'package_type': 'not_food_package'}]:
            with self.subTest(signal=signal), self.local_camera(detailed=detail):
                with vision.request_scope(True), patch.object(vision, 'extract_front', return_value=visual_fact(**signal)):
                    result, facts = shopping.analyze(photo(), Profile(allergens=['우유']), allow_generation=True)
                self.assertIsNone(facts[0]['catalog_record'])
                self.assertEqual(result['allergen_results'][0]['decision'], 'UNKNOWN')

    def test_web_optin_propagates_inside_guest_retention_scope(self):
        with tempfile.TemporaryDirectory() as folder, self.local_camera(lookup=lambda *a, **kw: miss()):
            seen = []
            def request(*args, **kwargs):
                seen.append((vision.enabled_for_request(), _persistent.get()))
                return {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(visual_observation(), ensure_ascii=False)}]}}]}
            with patch.object(vision, 'LOCAL', Path(folder)), patch.object(vision, 'api_generation_enabled', return_value=True), patch.object(vision.gemini, 'request_json', side_effect=request), patch.object(api, 'analysis_owner', return_value='guest:front-routing-test'), patch.object(api, 'summary', return_value={}), patch.object(api.admin_store, 'record_analysis', return_value=None):
                client = TestClient(api.app)
                payload = {'profile': json.dumps({'allergens':['우유']}), 'visual_front': 'true', 'request_id': uuid.uuid4().hex}
                reply = client.post('/api/analyze', data=payload, files={'image': ('front.png', photo(), 'image/png')})
                retry = client.post('/api/analyze', data=payload, files={'image': ('front.png', photo(), 'image/png')})
                changed = client.post('/api/analyze', data={**payload, 'visual_front': 'false'}, files={'image': ('front.png', photo(), 'image/png')})
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertEqual(retry.status_code, 200, retry.text)
            self.assertEqual(reply.json()['analysis_id'], retry.json()['analysis_id'])
            self.assertEqual(changed.status_code, 409)
            self.assertEqual(seen, [(True, False)])
            self.assertEqual(list(Path(folder).rglob('*')), [])
            self.assertEqual(reply.json()['front_candidates'][0]['candidate_source'], 'vlm_front')
        self.assertFalse(vision.enabled_for_request())


if __name__=='__main__':
    unittest.main()
