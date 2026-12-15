"""Exercise the HTTP service with a failed provider and real local verification.

Images/OCR are synthetic; provider, storage and physical OCR are isolated.
"""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
import app as webapp
from eyes import accounts, admin_store, pipeline
from eyes.gemini import GeminiError


class LocalFallbackServiceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        local = Path(directory.name)
        self.ocr = {'engine': 'synthetic-base-ocr', 'cache_hit': False, 'latency_seconds': 0,
                    'lines': [{'id': str(i), 'text': text, 'confidence': .99,
                               'polygon': [[20, y], [380, y], [380, y+20], [20, y+20]]}
                              for i, (text, y) in enumerate([
                                  ('제품명: 검사용과자', 20), ('내용량: 100g', 60),
                                  ('원재료명: 밀가루, 우유분말', 100), ('우유, 밀 함유', 140)])]}
        failure = GeminiError(503, 'synthetic unavailable', category='http')
        failure.attempts = [{'attempt': 1, 'status': 'error', 'http_status': 503, 'seconds': .01}]
        for item in [patch.object(pipeline, 'LOCAL', local),
                     patch.object(accounts, 'LOCAL', local), patch.object(admin_store, 'LOCAL', local),
                     patch.object(webapp, '_sessions', {}), patch.object(webapp, '_ended_guests', {}),
                     patch('eyes.pipeline.api_generation_enabled', return_value=True),
                     patch('eyes.shopping.read_image', return_value=self.ocr),
                     patch('eyes.pipeline.read_image', return_value=self.ocr),
                     patch('eyes.shopping.product_db.load_products', return_value=[]),
                     patch('eyes.shopping.product_db.lookup', return_value={'status': 'not_found', 'product': None, 'candidates': []}),
                     patch('eyes.shopping.decode_barcodes', return_value=[]),
                     patch('eyes.pipeline.read_ingredient_rows', side_effect=AssertionError('No extra OCR')),
                     patch('eyes.pipeline.read_allergen_rows', side_effect=AssertionError('No extra OCR'))]:
            item.start()
            self.addCleanup(item.stop)
        provider = patch('eyes.pipeline.generate_observation', side_effect=failure)
        self.provider = provider.start()
        self.addCleanup(provider.stop)
        self.client = TestClient(webapp.app)
        image = io.BytesIO()
        Image.new('RGB', (400, 350), 'blue').save(image, 'PNG')
        self.photo = image.getvalue()
        self.headers = {'X-Eyes-Guest': 'e'*32}

    def upload(self):
        response = self.client.post('/api/analyze', headers=self.headers,
                                    files={'image': ('synthetic.png', self.photo, 'image/png')},
                                    data={'profile': json.dumps({'allergens': ['우유', '땅콩']})})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def assert_local(self, result):
        self.assertEqual(result['model'], 'local-ocr-rules')
        self.assertEqual(result['extraction_method'], 'local_ocr_rules_fallback')
        self.assertTrue(result['fallback_used'])
        self.assertEqual(result['fallback_reason'], 'provider_unavailable')
        self.assertEqual(len(result['provider_attempts']), 1)
        self.assertEqual(result['speech'].count(result['processing_notice']), 1)
        self.assertNotIn('synthetic unavailable', result['speech'])

    def test_upload_recovers_supported_allergen_and_one_clear_uncertainty(self):
        result = self.upload()
        self.assert_local(result)
        self.assertEqual({x['allergen']: x['decision'] for x in result['allergen_results']},
                         {'우유': 'CONTAINS', '땅콩': 'UNKNOWN'})
        self.assertLess(result['speech'].index('함유 표시'), result['speech'].index(result['processing_notice']))
        self.assertEqual(result['speech'].count('주의해 주세요'), 1)
        self.assertTrue(result['needs_additional_image'])
        self.assertEqual(self.provider.call_count, 1)

    def test_profile_change_preserves_local_provenance_without_another_request(self):
        initial = self.upload()
        response = self.client.post('/api/rephrase', headers=self.headers,
                                    json={'analysis_id': initial['analysis_id'], 'profile': {'allergens': ['밀', '땅콩']}})
        self.assertEqual(response.status_code, 200, response.text)
        changed = response.json()
        self.assert_local(changed)
        self.assertEqual({x['allergen']: x['decision'] for x in changed['allergen_results']},
                         {'밀': 'CONTAINS', '땅콩': 'UNKNOWN'})
        self.assertEqual(self.provider.call_count, 1)

    def test_explicit_single_image_restart_keeps_actual_model_and_no_new_request(self):
        initial = self.upload()
        response = self.client.post('/api/restart-from-image', headers=self.headers,
                                    json={'analysis_id': initial['analysis_id'], 'image_index': 0,
                                          'profile': {'allergens': ['우유', '땅콩']}})
        self.assertEqual(response.status_code, 200, response.text)
        self.assert_local(response.json())
        self.assertEqual(len(response.json()['images']), 1)
        self.assertEqual(self.provider.call_count, 1)


if __name__ == '__main__':
    unittest.main()
