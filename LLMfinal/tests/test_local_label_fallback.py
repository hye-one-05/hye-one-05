"""Offline provider failures with real OCR-rule and evidence-check execution."""
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eyes import gemini, pipeline
from eyes.budget import BudgetError
from eyes.cache_policy import CacheMissError
from eyes.config import MODEL, PaidApiDisabledError
from eyes.gemini import GeminiError
from eyes.ocr_rules import extract_ocr_observation
from eyes.personalization import Profile


def line(text, y):
    return {'id': 'L' + str(y), 'text': text, 'confidence': .99,
            'polygon': [[20, y], [380, y], [380, y + 20], [20, y + 20]]}


def picture():
    stream = io.BytesIO()
    Image.new('RGB', (400, 350), 'blue').save(stream, 'PNG')
    return stream.getvalue()


def ocr():
    return {'engine': 'synthetic-base-ocr', 'lines': [
        line('제품명: 검사용과자', 10), line('내용량: 100g', 50),
        line('우유, 밀 함유', 90), line('100g당', 130), line('당류 5g', 170)],
        'latency_seconds': .01, 'cache_hit': False}


def response(observation):
    return {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
        {'text': json.dumps(observation, ensure_ascii=False)}]}}],
        'modelVersion': 'synthetic-provider-version', 'usageMetadata': {'promptTokenCount': 1}}


class LocalLabelFallbackTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.local = Path(self.temporary.name)
        self.patches = [patch('eyes.pipeline.LOCAL', self.local),
                        patch('eyes.pipeline.api_generation_enabled', return_value=True),
                        patch('eyes.pipeline.read_image', return_value=ocr()),
                        patch('eyes.pipeline.read_ingredient_rows', side_effect=AssertionError('No extra OCR')),
                        patch('eyes.pipeline.read_allergen_rows', side_effect=AssertionError('No extra OCR'))]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def failure(self, code=503, category='provider'):
        error = GeminiError(code, 'synthetic failure', category=category)
        error.attempts = [{'attempt': 1, 'status': 'error', 'http_status': code, 'seconds': .01}]
        return error

    def extract_failure(self, error=None, **options):
        with patch('eyes.pipeline.generate_observation', side_effect=error or self.failure()) as generate:
            result = pipeline.extract_image(picture(), **options)
        return result, generate

    def test_503_returns_only_supported_facts_with_local_model_provenance(self):
        result, generate = self.extract_failure()
        self.assertEqual(result['model'], 'local-ocr-rules')
        self.assertTrue(result['fallback_used'])
        self.assertEqual(result['fallback_reason'], 'provider_unavailable')
        self.assertEqual(result['provider_model'], MODEL)
        self.assertEqual(len(result['provider_attempts']), 1)
        self.assertIsNone(result['usage'])
        self.assertNotIn('raw_response', result)
        self.assertEqual(generate.call_args.kwargs, {'max_attempts': 1, 'timeout_seconds': 20})
        self.assertEqual({x['allergen']: x['kind'] for x in result['verified']['allergens']},
                         {'우유': 'CONTAINS', '밀': 'CONTAINS'})
        self.assertEqual(result['verified']['sugar'], {'value_g': 5, 'basis': '100g당'})
        spoken = pipeline.describe_facts([result], Profile(allergens=['우유', '땅콩']))
        self.assertEqual({x['allergen']: x['decision'] for x in spoken['allergen_results']},
                         {'우유': 'CONTAINS', '땅콩': 'UNKNOWN'})
        self.assertIn('로컬 OCR', spoken['source_scope_note'])
        self.assertEqual(spoken['model'], 'local-ocr-rules')

    def test_fallback_does_not_write_or_replace_the_gemini_cache(self):
        folder = self.local / 'cache/extractions'
        folder.mkdir(parents=True)
        old = folder / 'unrelated.json'
        old.write_bytes(b'unchanged cache bytes')
        with patch('eyes.pipeline.write_cache') as writer:
            self.extract_failure()
        writer.assert_not_called()
        self.assertEqual(old.read_bytes(), b'unchanged cache bytes')
        self.assertEqual(list(folder.iterdir()), [old])

    def test_later_success_is_real_generation_and_is_not_masked_by_fallback_cache(self):
        obs = extract_ocr_observation(ocr()).model_dump()
        with patch('eyes.pipeline.generate_observation', side_effect=[self.failure(), response(obs)]) as generate:
            first = pipeline.extract_image(picture())
            second = pipeline.extract_image(picture())
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(first['model'], 'local-ocr-rules')
        self.assertEqual(second['model'], MODEL)
        self.assertFalse(second['cache_hit'])
        self.assertEqual(len(list((self.local / 'cache/extractions').glob('*.json'))), 1)

    def test_known_network_failure_uses_the_same_verified_local_route(self):
        result, _ = self.extract_failure(self.failure(None, 'network'))
        self.assertEqual(result['fallback_reason'], 'network_unavailable')
        self.assertEqual(result['provider_error_category'], 'network')

    def test_no_local_text_stays_unknown_and_requests_a_new_label(self):
        with patch('eyes.pipeline.read_image', return_value={'engine': 'test', 'lines': [], 'latency_seconds': 0}):
            result, _ = self.extract_failure()
        output = pipeline.describe_facts([result], Profile(allergens=['우유', '땅콩']))
        self.assertTrue(output['needs_additional_image'])
        self.assertTrue(all(x['decision'] == 'UNKNOWN' for x in output['allergen_results']))
        self.assertIsNone(output['sugar'])

    def test_negative_label_is_not_promoted_by_failure_recovery(self):
        negative = {'engine': 'test', 'lines': [line('알레르기 성분', 10), line('우유 성분이 없습니다', 50)]}
        with patch('eyes.pipeline.read_image', return_value=negative):
            result, _ = self.extract_failure()
        output = pipeline.describe_facts([result], Profile(allergens=['우유']))
        self.assertEqual(output['allergen_results'][0]['decision'], 'UNKNOWN')

    def test_same_local_fact_can_be_personalized_without_another_request(self):
        result, generate = self.extract_failure()
        original = copy.deepcopy(result)
        milk = pipeline.describe_facts([result], Profile(allergens=['우유']))
        peanut = pipeline.describe_facts([result], Profile(allergens=['땅콩']))
        self.assertEqual(milk['allergen_results'][0]['decision'], 'CONTAINS')
        self.assertEqual(peanut['allergen_results'][0]['decision'], 'UNKNOWN')
        self.assertEqual(result, original)
        generate.assert_called_once()

    def test_auth_quota_unknown_or_bad_response_errors_are_not_recovered(self):
        for code, category in [(400, 'http'), (401, 'http'), (403, 'http'), (429, 'http'),
                               (None, 'provider'), (None, 'response_decode')]:
            error = self.failure(code, category)
            with self.subTest(code=code, category=category), patch('eyes.pipeline.local_label_fallback') as fallback, \
                    patch('eyes.pipeline.generate_observation', side_effect=error):
                with self.assertRaises(GeminiError) as caught:
                    pipeline.extract_image(picture())
                self.assertIs(caught.exception, error)
                fallback.assert_not_called()

    def test_budget_denial_is_not_bypassed_with_fallback(self):
        with patch('eyes.pipeline.generate_observation', side_effect=BudgetError('blocked')), \
                patch('eyes.pipeline.local_label_fallback') as fallback:
            with self.assertRaises(BudgetError):
                pipeline.extract_image(picture())
            fallback.assert_not_called()

    def test_cache_only_request_never_attempts_ocr_model_or_fallback(self):
        with patch('eyes.pipeline.read_image') as reader, patch('eyes.pipeline.generate_observation') as generate, \
                patch('eyes.pipeline.local_label_fallback') as fallback:
            with self.assertRaises(CacheMissError):
                pipeline.extract_image(picture(), allow_generation=False)
            for mocked in [reader, generate, fallback]:
                mocked.assert_not_called()

    def test_unconfirmed_free_project_never_attempts_ocr_model_or_fallback(self):
        with patch('eyes.pipeline.api_generation_enabled', return_value=False), patch('eyes.pipeline.read_image') as reader, \
                patch('eyes.pipeline.generate_observation') as generate, patch('eyes.pipeline.local_label_fallback') as fallback:
            with self.assertRaises(PaidApiDisabledError):
                pipeline.extract_image(picture())
            for mocked in [reader, generate, fallback]:
                mocked.assert_not_called()

    def test_no_ocr_mode_never_silently_enables_local_rules_or_ocr(self):
        with patch('eyes.pipeline.read_image') as reader, patch('eyes.pipeline.generate_observation', side_effect=self.failure()), \
                patch('eyes.pipeline.local_label_fallback') as fallback:
            with self.assertRaises(GeminiError):
                pipeline.extract_image(picture(), use_ocr=False)
            reader.assert_not_called()
            fallback.assert_not_called()

    def test_model_schema_failure_is_still_a_failure_with_raw_response_preserved(self):
        malformed = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': '{bad'}]}}]}
        with patch('eyes.pipeline.generate_observation', return_value=malformed), patch('eyes.pipeline.local_label_fallback') as fallback:
            with self.assertRaises(ValueError):
                pipeline.extract_image(picture())
            fallback.assert_not_called()
        self.assertEqual(len(list((self.local / 'cache/failed_responses').glob('*.json'))), 1)
        self.assertEqual(len(list((self.local / 'cache/extractions').glob('*.json'))), 0)

    def test_followup_success_does_not_keep_a_stale_current_fallback_flag(self):
        first, _ = self.extract_failure()
        second = copy.deepcopy(first)
        second.update(model=MODEL, fallback_used=False, fallback_reason=None, image_id='second')
        result = pipeline.describe_facts([first, second], Profile(allergens=['우유']))
        self.assertEqual(result['model'], MODEL)
        self.assertFalse(result['fallback_used'])
        self.assertEqual(result['models_used'], ['local-ocr-rules', MODEL])


class BoundedProviderTransportTests(unittest.TestCase):
    def test_live_single_attempt_does_not_retry_a_503(self):
        with patch('eyes.gemini.request_json', side_effect=GeminiError(503, 'busy')) as request, \
                patch('eyes.gemini.time.sleep') as sleep:
            with self.assertRaises(GeminiError) as error:
                gemini.generate_observation('gemini-test', 'image', 'prompt', {}, max_attempts=1, timeout_seconds=20)
            self.assertEqual(request.call_count, 1)
            self.assertEqual(request.call_args.kwargs['timeout'], 20)
            self.assertEqual(len(error.exception.attempts), 1)
            sleep.assert_not_called()

    def test_transport_and_response_decode_failures_have_distinct_categories(self):
        for transport, category in [(URLError('offline'), 'network'), (TimeoutError(), 'network'),
                                    (OSError('reset'), 'network'), (io.BytesIO(b'{bad'), 'response_decode')]:
            with self.subTest(category=category, transport=type(transport).__name__), \
                    patch('eyes.gemini.api_generation_enabled', return_value=True), \
                    patch('eyes.gemini.load_gemini_api_key', return_value='synthetic-key'), \
                    patch('eyes.gemini.reserve', return_value='free:synthetic'), \
                    patch('eyes.gemini.settle'), patch('eyes.gemini.urllib.request.build_opener') as opener:
                if isinstance(transport, Exception):
                    opener.return_value.open.side_effect = transport
                else:
                    opener.return_value.open.return_value = transport
                with self.assertRaises(GeminiError) as error:
                    gemini.request_json('models/gemini-test:generateContent', {})
                self.assertEqual(error.exception.category, category)

    def test_local_budget_write_failure_is_not_mislabeled_as_network(self):
        with patch('eyes.gemini.api_generation_enabled', return_value=True), \
                patch('eyes.gemini.load_gemini_api_key', return_value='synthetic-key'), \
                patch('eyes.gemini.reserve', return_value='free:synthetic'), \
                patch('eyes.gemini.settle', side_effect=OSError('local ledger unavailable')), \
                patch('eyes.gemini.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value = io.BytesIO(b'{"usageMetadata": {}}')
            with self.assertRaisesRegex(OSError, 'local ledger unavailable'):
                gemini.request_json('models/gemini-test:generateContent', {})


if __name__ == '__main__':
    unittest.main()
