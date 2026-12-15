import copy
import unittest
from unittest.mock import patch
from eyes.pipeline import verify_with_detail


def observation():
    unseen = {'status': 'not_visible', 'value': None, 'evidence_text': None}
    return {'product_name': copy.deepcopy(unseen), 'net_quantity': copy.deepcopy(unseen),
            'ingredients': copy.deepcopy(unseen), 'allergen_label_status': 'partly_readable',
            'allergen_declarations': [{'allergen': '땅콩', 'kind': 'MAY_CONTAIN', 'evidence_text': '땅콩 혼입가능'}],
            'ingredient_mentions': [], 'sugar': {'status': 'not_visible', 'value_g': None, 'basis': None, 'evidence_text': None},
            'needs_additional_image': True, 'requested_region': '원재료 표시'}


def line():
    return {'id': 'A001', 'text': '땅콩 혼입가능', 'confidence': .99,
            'polygon': [[10, 10], [180, 10], [180, 30], [10, 30]], 'pass_id': 'warning_rows'}


class VerificationScheduleTests(unittest.TestCase):
    def test_targeted_warning_recovery_avoids_four_tile_pass(self):
        value = {'image_id': 'test', 'observation': observation(), 'ocr': {'engine': 'paddle', 'lines': []}}
        with patch('eyes.pipeline.read_allergen_rows', return_value={'lines': [line()], 'latency_seconds': .2}) as targeted, \
             patch('eyes.pipeline.read_image', side_effect=AssertionError('unneeded broad OCR')):
            output = verify_with_detail(value, b'image')
            self.assertEqual(output['verified']['allergens'], [{'allergen': '땅콩', 'kind': 'MAY_CONTAIN'}])
            verify_with_detail(output, b'image')
            self.assertEqual(targeted.call_count, 1)

    def test_empty_targeted_recovery_still_uses_broad_fallback_once(self):
        value = {'image_id': 'test', 'observation': observation(), 'ocr': {'engine': 'paddle', 'lines': []}}
        with patch('eyes.pipeline.read_allergen_rows', return_value={'lines': [], 'latency_seconds': .1}), \
             patch('eyes.pipeline.read_image', return_value={'lines': [line()], 'engine': 'detail', 'latency_seconds': 1}) as broad:
            output = verify_with_detail(value, b'image')
            self.assertEqual(len(output['verified']['allergens']), 1)
            verify_with_detail(output, b'image')
            self.assertEqual(broad.call_count, 1)

    def test_disabled_ocr_does_not_enable_inference(self):
        value = {'image_id': 'test', 'observation': observation(), 'ocr': {'engine': 'disabled', 'lines': []}}
        with patch('eyes.pipeline.read_allergen_rows', side_effect=AssertionError('disabled')), \
             patch('eyes.pipeline.read_image', side_effect=AssertionError('disabled')):
            self.assertEqual(verify_with_detail(value, b'image')['verified']['allergens'], [])


if __name__ == '__main__':
    unittest.main()
