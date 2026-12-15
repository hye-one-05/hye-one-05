"""Public replay exercises real personalization without running image inference."""
import io
import json
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import app
from eyes import accounts, admin_store, public_demo, product_db
from eyes.analysis_progress import ProgressStore
from eyes.personalization import Profile


class PublicReplayTests(unittest.TestCase):
    def setUp(self):
        self.guard = patch('eyes.shopping.read_image', side_effect=AssertionError('OCR must not run'))
        self.guard.start()
        self.model = patch('eyes.shopping.pipeline.extract_image', side_effect=AssertionError('VLM must not run'))
        self.model.start()

    def tearDown(self):
        self.model.stop()
        self.guard.stop()

    def test_saved_label_has_ocr_supported_milk_and_sugar(self):
        result, facts, preview = public_demo.replay('replay-l002', Profile(allergens=['우유']))
        self.assertEqual(result['allergen_results'][0]['decision'], 'CONTAINS')
        self.assertEqual(result['sugar'], {'value_g': 2.4, 'basis': '1개(50g)당'})
        self.assertTrue(any(item['status'] == 'OCR_SUPPORTED' for item in result['evidence']))
        self.assertTrue(result['replay_mode'])
        self.assertFalse(result['new_ocr_inference'])
        self.assertFalse(result['new_model_inference'])
        self.assertEqual(result['source_mode'], 'stored_replay')
        self.assertEqual(result['replay_source_mode'], 'label')
        self.assertIn('새 사진의 OCR 또는 AI 분석 결과가 아닙니다', result['speech'])
        self.assertIn('실제 상품 사진이 아닙니다'.encode(), preview)
        self.assertEqual(len(facts), 1)
        self.assertIn('저장 분석 재생', result['speech'])
        self.assertEqual(result['narration_version'], 'service-v8')
        self.assertTrue(all(not item.get('lines') and item.get('image_id') is None for item in result['evidence']))
        self.assertTrue(all(item['evidence_origin'] == 'stored_ocr' for item in result['evidence']))
        self.assertTrue(any(item.get('lines') and item.get('image_id') for item in facts[0]['verified']['evidence']))

    def test_profile_is_recalculated_with_explicit_mass_basis(self):
        first, facts, _ = public_demo.replay('replay-l002', Profile(allergens=['우유']))
        second = public_demo.describe(facts, Profile(sugar_limit_g_per_100g=10))
        self.assertNotEqual(first['speech'], second['speech'])
        self.assertEqual(second['allergen_results'], [])
        self.assertEqual(second['sugar_comparison']['decision'], 'WITHIN_LIMIT')
        self.assertEqual(second['sugar_comparison']['value_g_per_100g'], 4.8)
        third = public_demo.describe(facts, Profile(sugar_limit_g_per_100g=4))
        self.assertEqual(third['sugar_comparison']['decision'], 'EXCEEDS_LIMIT')

    def test_missing_sugar_requests_specific_region(self):
        result, _, _ = public_demo.replay('replay-s001', Profile(sugar_limit_g_per_100g=10))
        self.assertIsNone(result['sugar'])
        self.assertTrue(result['needs_additional_image'])
        self.assertIn('영양성분표', result['requested_region'])
        self.assertIn('당류', result['requested_region'])

    def test_catalog_selection_does_not_claim_image_recognition(self):
        # Use a fixed freshness check; a public test should not expire in 90 days.
        with patch.object(product_db, 'fresh', return_value=True):
            result, facts, _ = public_demo.replay('replay-nacho-db', Profile(allergens=['우유', '대두', '밀']))
        self.assertEqual(result['source_mode'], 'stored_replay')
        self.assertEqual(result['replay_source_mode'], 'catalog')
        self.assertEqual(result['product_name'], '도도한나쵸 치즈맛')
        self.assertEqual({x['decision'] for x in result['allergen_results']}, {'CONTAINS'})
        self.assertEqual(facts[0]['catalog_lookup']['method'], 'user_selected_stored_db_example')
        self.assertIn('자동 카메라 식별 결과가 아닙니다', result['speech'])
        self.assertTrue(result['needs_additional_image'])

    def test_catalog_expiration_never_replays_positive_claim(self):
        with patch.object(product_db, 'fresh', return_value=False):
            result, _, _ = public_demo.replay('replay-nacho-db', Profile(allergens=['우유']))
        self.assertTrue(result['catalog_snapshot_stale'])
        self.assertEqual(result['allergen_results'][0]['decision'], 'UNKNOWN')
        self.assertTrue(result['needs_additional_image'])
        self.assertNotIn('우유의 함유 표시가 있습니다', result['speech'])

    def test_public_fixture_whitelist_and_cards(self):
        forbidden = {'raw_response', 'usage', 'provider_attempts', 'latency_seconds', 'profile',
                     'api_key', 'password', 'local_path', 'normalized_path'}
        def inspect(value):
            if isinstance(value, dict):
                self.assertFalse(forbidden.intersection(value))
                for child in value.values(): inspect(child)
            elif isinstance(value, list):
                for child in value: inspect(child)
        for sid in public_demo.IDS:
            row = json.loads((public_demo.FOLDER / (sid + '.json')).read_text(encoding='utf-8'))
            inspect(row)
            self.assertTrue(row['source_url'].startswith('https://'))
            svg = public_demo.card(sid).decode()
            self.assertIn(row['source_url'].replace('&', '&amp;'), svg)
            self.assertNotIn('<image', svg)
            self.assertNotIn('<script', svg)
            self.assertNotIn('data:image', svg)

    def test_missing_public_files_are_not_offered(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(public_demo, 'FOLDER', Path(folder)):
            self.assertEqual(public_demo.samples(), [])


class PublicReplayApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(accounts, 'LOCAL', Path(self.tmp.name)),
            patch.object(admin_store, 'LOCAL', Path(self.tmp.name)),
            patch.object(app, '_sessions', {}), patch.object(app, '_ended_guests', {}),
            patch.object(app, 'analysis_progress', ProgressStore()),
            patch.object(app, 'summary', return_value={}),
            patch.object(app, 'analyze', side_effect=AssertionError('No new image analysis in replay')),
            patch('eyes.shopping.read_image', side_effect=AssertionError('No OCR in replay')),
            patch('eyes.shopping.pipeline.extract_image', side_effect=AssertionError('No VLM in replay')),
        ]
        for guard in self.patches: guard.start()
        self.client = TestClient(app.app)
        self.headers = {'X-Eyes-Guest': 'a' * 32}

    def tearDown(self):
        self.client.close()
        for guard in reversed(self.patches): guard.stop()
        self.tmp.cleanup()

    def sample(self, sid='replay-l002', profile=None, **extra):
        return self.client.post('/api/analyze-sample', headers=self.headers,
                                json={'sample_id': sid, 'profile': profile or {'allergens': ['우유']}, **extra})

    def test_samples_images_session_and_owner_isolation(self):
        listed = self.client.get('/api/samples').json()
        self.assertEqual([row['id'] for row in listed[:3]], list(public_demo.IDS))
        for sid in public_demo.IDS:
            response = self.sample(sid)
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertTrue(result['replay_mode'])
            self.assertEqual(result['model'], 'stored-result-replay')
            self.assertEqual(result['latency_seconds'], 0)
            self.assertEqual(result['source_mode'], 'stored_replay')
            self.assertEqual(result['images'][0]['size'], [1200, 760])
            self.assertTrue(result['images'][0]['replay_preview'])
            url = '/api/images/' + result['analysis_id'] + '/0'
            image = self.client.get(url, headers=self.headers)
            self.assertEqual(image.status_code, 200)
            self.assertIn('image/svg+xml', image.headers['content-type'])
            self.assertEqual(self.client.get(url, headers={'X-Eyes-Guest': 'b' * 32}).status_code, 404)
            self.assertIn('image/svg+xml', self.client.get('/api/samples/' + sid + '/image').headers['content-type'])
        self.assertFalse(list(Path(self.tmp.name).rglob('*')))

    def test_rephrase_uses_new_profile_without_new_inference(self):
        first = self.sample().json()
        response = self.client.post('/api/rephrase', headers=self.headers,
                                    json={'analysis_id': first['analysis_id'], 'profile': {'sugar_limit_g_per_100g': 10}})
        self.assertEqual(response.status_code, 200, response.text)
        second = response.json()
        self.assertTrue(second['replay_mode'])
        self.assertEqual(second['analysis_id'], first['analysis_id'])
        self.assertEqual(second['model'], 'stored-result-replay')
        self.assertEqual(second['images'], first['images'])
        self.assertNotEqual(first['speech'], second['speech'])

    def test_request_id_is_idempotent_and_cannot_change_profile(self):
        rid = uuid.uuid4().hex
        first = self.sample(request_id=rid)
        second = self.sample(request_id=rid)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()['analysis_id'], second.json()['analysis_id'])
        self.assertEqual(self.sample(request_id=rid, profile={'allergens': ['땅콩']}).status_code, 409)

    def test_saved_example_is_not_merged_with_other_sample(self):
        previous = self.sample().json()['analysis_id']
        response = self.sample('replay-s001', previous_id=previous)
        self.assertEqual(response.status_code, 400)
        self.assertIn('합치지 않습니다', response.json()['detail'])

    def test_replay_cannot_be_confirmed_as_a_camera_candidate(self):
        result = self.sample().json()
        response = self.client.post('/api/confirm-product', headers=self.headers,
                                    json={'analysis_id': result['analysis_id'], 'product_id': 'any-product', 'profile': {}})
        self.assertEqual(response.status_code, 400)
        self.assertIn('자동 인식한 상품 후보가 없습니다', response.json()['detail'])

    def test_ended_guest_cannot_restart_replay_and_status_is_private(self):
        rid = uuid.uuid4().hex
        result = self.sample(request_id=rid)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.client.get('/api/analysis-progress/' + rid, headers=self.headers).json()['state'], 'complete')
        self.assertEqual(self.client.get('/api/analysis-progress/' + rid, headers={'X-Eyes-Guest': 'b' * 32}).status_code, 404)
        self.client.post('/api/guest/end', headers=self.headers, json={})
        self.assertEqual(self.sample().status_code, 410)

    def test_new_photo_discards_replay_facts_instead_of_merging(self):
        previous = self.sample().json()['analysis_id']
        image = io.BytesIO()
        Image.new('RGB', (80, 80), 'white').save(image, format='PNG')
        current = {'analysis_id': uuid.uuid4().hex, 'speech': '새 사진의 표시입니다.', 'source_mode': 'label'}
        facts = [{'image_id': 'new-photo', 'image_meta': {'size': [80, 80]}}]
        with patch.object(public_demo, 'ocr_status', return_value={'ready': True, 'missing_modules': []}), \
                patch.object(app, 'analyze', return_value=(current, facts)) as analyze:
            response = self.client.post('/api/analyze', headers=self.headers,
                                        files={'image': ('photo.png', image.getvalue(), 'image/png')},
                                        data={'profile': '{}', 'previous_id': previous})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(analyze.call_args.args[2])
        self.assertIn('저장 예시와 정보를 합치지 않고', response.json()['speech'])
        self.assertEqual(len(app._sessions[current['analysis_id']]['facts']), 1)
        self.assertNotIn('public_demo_id', app._sessions[current['analysis_id']]['facts'][0])

    def test_new_photo_without_ocr_returns_setup_guidance(self):
        image = io.BytesIO()
        Image.new('RGB', (80, 80), 'white').save(image, format='PNG')
        with patch.object(public_demo, 'ocr_status', return_value={'ready': False, 'missing_modules': ['paddleocr']}):
            response = self.client.post('/api/analyze', headers=self.headers,
                                        files={'image': ('photo.png', image.getvalue(), 'image/png')},
                                        data={'profile': json.dumps({'allergens': ['우유']})})
            self.assertEqual(response.status_code, 503, response.text)
            self.assertIn('setup.ps1', response.json()['detail'])
            guidance = app.check_camera_frame(image.getvalue(), False)
            self.assertFalse(guidance['ready'])
            self.assertEqual(guidance['code'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
