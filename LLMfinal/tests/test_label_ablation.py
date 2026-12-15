import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eyes.label_ablation import METHODS, common_ocr, digest_json, grounded_output, request_body, run_model
from eyes.personalization import Profile


def missing_observation():
    missing = {'status': 'not_visible', 'value': None, 'evidence_text': None}
    return {'product_name': dict(missing), 'net_quantity': dict(missing),
            'ingredients': dict(missing), 'allergen_label_status': 'not_visible',
            'allergen_declarations': [], 'ingredient_mentions': [],
            'sugar': {'status': 'not_visible', 'value_g': None, 'basis': None, 'evidence_text': None},
            'needs_additional_image': True, 'requested_region': '표시사항'}


class AblationControlsTests(unittest.TestCase):
    def setUp(self):
        self.ocr = {'engine': 'test', 'lines': [
            {'id': 'L001', 'text': '우유 함유', 'confidence': .99,
             'polygon': [[0, 0], [100, 0], [100, 20], [0, 20]]}],
            'detail_lines': [{'text': '땅콩 함유'}], 'ingredient_lines': [{'text': '밀'}]}
        self.profile = Profile(allergens=['우유', '땅콩'])

    def test_extra_model_triggered_ocr_is_not_available_to_either_method(self):
        frozen = common_ocr(self.ocr)
        self.assertNotIn('detail_lines', frozen)
        self.assertNotIn('ingredient_lines', frozen)
        frozen['lines'][0]['text'] = '수정'
        self.assertEqual(self.ocr['lines'][0]['text'], '우유 함유')

    def test_identity_only_ocr_cannot_supply_food_evidence(self):
        self.ocr['lines'][0]['identity_only'] = True
        self.assertEqual(common_ocr(self.ocr)['lines'], [])

    def test_b_has_profile_but_no_ocr_c_has_ocr_but_no_profile(self):
        b = request_body(METHODS[1], b'image', self.ocr, self.profile)
        c = request_body(METHODS[2], b'image', self.ocr, self.profile)
        self.assertIn('우유 함유', json.dumps(c, ensure_ascii=False))
        self.assertNotIn('우유 함유', json.dumps(b, ensure_ascii=False))
        self.assertNotIn(self.profile.model_dump_json(), json.dumps(c, ensure_ascii=False))
        self.assertEqual(b['generationConfig']['maxOutputTokens'], c['generationConfig']['maxOutputTokens'])
        self.assertEqual(b['contents'][0]['parts'][-1], c['contents'][0]['parts'][-1])

    def test_same_grounding_for_candidate_is_repeatable_without_mutation(self):
        obs = missing_observation()
        obs['allergen_label_status'] = 'partly_readable'
        obs['allergen_declarations'] = [{'allergen': '우유', 'kind': 'CONTAINS', 'evidence_text': '우유 함유'}]
        before = copy.deepcopy((obs, self.ocr))
        first = grounded_output(obs, self.ocr, 'image', self.profile)
        second = grounded_output(obs, self.ocr, 'image', self.profile)
        self.assertEqual(first, second)
        self.assertEqual((obs, self.ocr), before)
        claims = {x['allergen']: x['decision'] for x in first['output']['allergen_results']}
        self.assertEqual(claims, {'우유': 'CONTAINS', '땅콩': 'UNKNOWN'})
        self.assertEqual(first['ocr_sha256'], digest_json(common_ocr(self.ocr)))

    def test_generation_is_disabled_by_default(self):
        with patch('eyes.label_ablation.gemini.request_json') as request:
            with self.assertRaises(ValueError):
                run_model(METHODS[1], b'image', self.ocr, 'image', self.profile)
        request.assert_not_called()

    def test_failed_request_is_not_retried_or_turned_into_unknown_success(self):
        with patch('eyes.label_ablation.gemini.request_json', side_effect=TimeoutError) as request:
            with self.assertRaises(TimeoutError):
                run_model(METHODS[2], b'image', self.ocr, 'image', self.profile, allow_generation=True)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.kwargs['timeout'], 45)

    def test_a_cannot_accidentally_send_a_model_request(self):
        with self.assertRaises(ValueError):
            request_body(METHODS[0], b'image', self.ocr, self.profile)


if __name__ == '__main__':
    unittest.main()
