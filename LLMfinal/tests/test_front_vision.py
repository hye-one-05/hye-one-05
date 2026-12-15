"""Image-only identity is a labelled suggestion, never synthetic OCR certainty."""
import copy
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes import front_vision as vision, product_db
from eyes.budget import BudgetError
from eyes.cache_policy import CacheMissError
from eyes.config import PaidApiDisabledError
from eyes.gemini import GeminiError
from eyes.privacy import retention_scope


def field(value=None, status=None):
    return {'status': status or ('visible' if value is not None else 'not_visible'),
            'value': value, 'evidence_text': value}


def observation(name='포카칩오리지널', brand='오리온', flavour='오리지널', quantity='66g', **extra):
    return {'product_name': field(name), 'brand': field(brand), 'flavour': field(flavour),
            'net_quantity': field(quantity), 'package_type': 'food_package',
            'multiple_products': False, 'foreign_market': False, **extra}


def image():
    stream = io.BytesIO()
    Image.new('RGB', (128, 128), 'yellow').save(stream, 'PNG')
    return stream.getvalue()


def response(value):
    return {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(value, ensure_ascii=False)}]}}],
            'modelVersion': 'test', 'usageMetadata': {'promptTokenCount': 10, 'candidatesTokenCount': 10}}


class FrontVisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products = product_db.load_products()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.local = Path(self.tmp.name)
        self.patch = patch.object(vision, 'LOCAL', self.local)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_one_image_only_request_has_no_ocr_profile_or_food_facts(self):
        with patch.object(vision, 'api_generation_enabled', return_value=True), patch.object(vision.gemini, 'request_json', return_value=response(observation())) as call:
            result = vision.extract_front(image(), allow_generation=True)
        self.assertEqual(call.call_count, 1)
        self.assertEqual(call.call_args.kwargs['timeout'], 15)
        body = call.call_args.args[1]
        parts = body['contents'][0]['parts']
        self.assertEqual(len([x for x in parts if 'inlineData' in x]), 1)
        self.assertNotIn('OCR', parts[0]['text'])
        self.assertNotIn('profile', json.dumps(body))
        self.assertEqual(result['source'], 'vlm_front')
        self.assertTrue(result['requires_user_confirmation'])
        self.assertNotIn('allergen_results', result)

    def test_cache_reuse_does_not_require_generation_or_touch_profile(self):
        with patch.object(vision, 'api_generation_enabled', return_value=True), patch.object(vision.gemini, 'request_json', return_value=response(observation())):
            first = vision.extract_front(image(), allow_generation=True)
        with patch.object(vision.gemini, 'request_json', side_effect=AssertionError('No model call')):
            second = vision.extract_front(image(), allow_generation=False)
        self.assertTrue(second['cache_hit'])
        self.assertEqual(second['physical_calls'], 0)
        self.assertEqual(first['observation'], second['observation'])
        self.assertEqual(len(list(self.local.rglob('*.json'))), 1)

    def test_guest_result_stays_in_memory(self):
        with retention_scope(False), patch.object(vision, 'api_generation_enabled', return_value=True), patch.object(vision.gemini, 'request_json', return_value=response(observation())):
            vision.extract_front(image(), allow_generation=True)
        self.assertEqual(list(self.local.rglob('*')), [])

    def test_cache_miss_and_free_policy_denial_never_call_provider(self):
        with patch.object(vision.gemini, 'request_json', side_effect=AssertionError('No call')):
            with self.assertRaises(CacheMissError):
                vision.extract_front(image())
            with patch.object(vision, 'api_generation_enabled', return_value=False):
                with self.assertRaises(PaidApiDisabledError):
                    vision.extract_front(image(), allow_generation=True)

    def test_quota_budget_and_503_are_propagated_without_retry(self):
        for error in [GeminiError(429, 'quota'), GeminiError(503, 'unavailable'), BudgetError('cap')]:
            with self.subTest(error=type(error).__name__), patch.object(vision, 'api_generation_enabled', return_value=True), patch.object(vision.gemini, 'request_json', side_effect=error) as call:
                with self.assertRaises(type(error)):
                    vision.extract_front(image(), allow_generation=True)
                self.assertEqual(call.call_count, 1)
        self.assertEqual(list(self.local.rglob('*.json')), [])

    def test_invalid_output_or_truncation_is_not_cached(self):
        invalid = observation()
        invalid['allergens'] = ['우유']
        for raw in [response(invalid), {'candidates': [{'finishReason': 'MAX_TOKENS'}]}]:
            with patch.object(vision, 'api_generation_enabled', return_value=True), patch.object(vision.gemini, 'request_json', return_value=raw):
                with self.assertRaises(ValueError):
                    vision.extract_front(image(), allow_generation=True)
        self.assertEqual(list(self.local.rglob('*.json')), [])

    def test_literal_quote_is_required(self):
        value = observation()
        value['brand']['evidence_text'] = 'CROWN'
        with self.assertRaises(ValidationError):
            vision.FrontObservation.model_validate(value)

    def test_same_image_concurrent_requests_share_one_physical_call(self):
        requested, release, waiter = threading.Event(), threading.Event(), threading.Event()
        wait_timeouts = []
        class ObservedFuture(Future):
            def result(self, timeout=None):
                wait_timeouts.append(timeout)
                waiter.set()
                return super().result(timeout)
        def request(*args, **kwargs):
            requested.set()
            self.assertTrue(release.wait(3))
            return response(observation())
        with patch.object(vision, 'Future', ObservedFuture), patch.object(vision, 'api_generation_enabled', return_value=True), patch.object(vision.gemini, 'request_json', side_effect=request) as call:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(vision.extract_front, image(), allow_generation=True)
                self.assertTrue(requested.wait(3))
                second = pool.submit(vision.extract_front, image(), allow_generation=True)
                try:
                    self.assertTrue(waiter.wait(3))
                finally:
                    release.set()
                results = [first.result(3), second.result(3)]
        self.assertEqual(call.call_count, 1)
        self.assertEqual(sum(x['physical_calls'] for x in results), 1)
        self.assertEqual(wait_timeouts, [15])

    def test_suggestions_require_selection_and_keep_model_provenance(self):
        value = observation()
        snapshot = copy.deepcopy(value)
        result = vision.suggest_front(value, self.products)
        self.assertIsInstance(result, list)
        self.assertEqual(result[0]['name'], '포카칩오리지널')
        self.assertTrue(all(c['candidate_source']=='vlm_front' for c in result))
        self.assertTrue(all(not {'product','verified','allergen_results','declarations'}.intersection(c) for c in result))
        self.assertFalse(any('ocr' in key or 'confidence' in key for c in result for key in c))
        self.assertEqual(value, snapshot)

    def test_flavour_size_and_manual_brand_conflicts_are_not_suggestions(self):
        p = next(p for p in self.products if p.name == '포카칩오리지널')
        for value in [observation(flavour='어니언'), observation(quantity='99g'),
                      observation(name='포카칩오리지널마라맛', flavour=None), observation(quantity='66g × 2')]:
            self.assertEqual(vision.suggest_front(value, [p]), [], value)
        manual = next(p for p in self.products if p.name=='오징어땅콩' and p.match_policy=='name_brand_quantity_or_barcode')
        self.assertEqual(vision.suggest_front(observation(name=manual.name, brand='크라운', flavour=None, quantity=manual.quantity), [manual]), [])

    def test_candidate_list_has_a_fixed_five_item_cap(self):
        p = next(p for p in self.products if p.name=='포카칩오리지널')
        products = [p.model_copy(update={'id':f'front-cap-{i}'}) for i in range(6)]
        result = vision.suggest_front(observation(brand=None), products)
        self.assertEqual(len(result), 5)
        self.assertEqual(len({item['id'] for item in result}), 5)

    def test_unseen_name_is_not_declared_missing_from_db(self):
        result = vision.suggest_front(observation(name='완전히새로운과자', brand=None, flavour=None, quantity=None), self.products)
        self.assertEqual(result, [])

    def test_multiple_foreign_nonfood_and_stale_photos_do_not_supply_candidates(self):
        for extra in [{'multiple_products': True}, {'foreign_market': True}, {'package_type': 'not_food_package'}]:
            self.assertEqual(vision.suggest_front(observation(**extra), self.products), [])
        stale = next(p for p in self.products if p.name == '포카칩오리지널').model_copy(deep=True)
        stale.source.retrieved_at = datetime.now(timezone.utc)-timedelta(days=100)
        self.assertEqual(vision.suggest_front(observation(), [stale]), [])


if __name__ == '__main__':
    unittest.main()
