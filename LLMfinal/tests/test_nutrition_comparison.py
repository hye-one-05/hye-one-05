import copy
import unittest
from eyes.nutrition import compare_sugar
from eyes.personalization import Profile, describe
from eyes.narration import refine


class NutritionComparisonTests(unittest.TestCase):
    def test_serving_basis_converts_and_preserves_original(self):
        sugar = {'value_g': 2.4, 'basis': '1봉지(50g)당'}
        before = copy.deepcopy(sugar)
        output = compare_sugar(sugar, 5)
        self.assertEqual(output['value_g_per_100g'], 4.8)
        self.assertEqual(output['decision'], 'WITHIN_LIMIT')
        self.assertEqual(sugar, before)

    def test_threshold_is_not_rounded_before_comparison(self):
        for limit, expected in [(4.8, 'WITHIN_LIMIT'), (4.79, 'EXCEEDS_LIMIT')]:
            self.assertEqual(compare_sugar({'value_g': 2.4, 'basis': '50g당'}, limit)['decision'], expected)

    def test_kg_and_total_pack_mass(self):
        self.assertEqual(compare_sugar({'value_g': 3, 'basis': '0.05kg당'}, 10)['value_g_per_100g'], 6)
        self.assertEqual(compare_sugar({'value_g': 3, 'basis': '총 내용량당'}, 10, '50g')['value_g_per_100g'], 6)

    def test_volume_unknown_serving_and_ambiguous_mass_are_not_converted(self):
        for basis, quantity in [('100mL당', '100g'), ('1회 제공량당', '500g'),
                                ('50g 또는 60g당', None), ('총내용량당', '50g×2개'),
                                ('0g당', None), ('총내용량당', '250mL'),
                                ('총내용량당', '50g x 12개'), ('총내용량당', '50g X 12개'),
                                ('총내용량당', '50g+50g'), ('총내용량당', '−50g'), ('−50g당', None)]:
            with self.subTest(basis=basis):
                self.assertEqual(compare_sugar({'value_g': 2.4, 'basis': basis}, 10, quantity)['decision'], 'UNKNOWN')

    def test_invalid_amounts_do_not_create_success(self):
        for value in [float('nan'), float('inf'), -1, 60]:
            self.assertEqual(compare_sugar({'value_g': value, 'basis': '50g당'}, 10)['decision'], 'UNKNOWN')

    def test_volume_limit_mismatch_does_not_request_a_futile_retake(self):
        verified = {'values': {'product_name': '시험음료', 'net_quantity': '200mL'},
                    'allergens': [], 'evidence': [], 'sugar': {'value_g': 5, 'basis': '200mL당'}}
        output = describe([verified], Profile(sugar_limit_g_per_100g=10))
        self.assertEqual(output['sugar_comparison']['reason'], 'volume_basis')
        self.assertFalse(output['needs_additional_image'])

    def test_normalized_decision_reaches_final_speech(self):
        verified = {'image_id': 'test', 'values': {'product_name': '시험상품', 'net_quantity': '50g', 'ingredients': '쌀'},
                    'allergens': [], 'evidence': [], 'sugar': {'value_g': 2.4, 'basis': '1봉지(50g)당'}}
        profile = Profile(sugar_limit_g_per_100g=4)
        output = describe([verified], profile)
        output['source_mode'] = 'label'
        output = refine(output, profile, [{'image_id': 'test', 'ocr': {'lines': []}, 'verified': verified}])
        self.assertEqual(output['sugar_comparison']['decision'], 'EXCEEDS_LIMIT')
        self.assertIn('100그램당 4.8그램', output['speech'])
        self.assertIn('초과', output['speech'])

    def test_total_basis_does_not_borrow_other_photos_unconfirmed_mass(self):
        verified = {'values': {'product_name': '시험상품'}, 'allergens': [], 'evidence': [],
                    'sugar': {'value_g': 2.4, 'basis': '총내용량당'}}
        output = describe([verified], Profile(sugar_limit_g_per_100g=10))
        self.assertEqual(output['sugar_comparison']['decision'], 'UNKNOWN')
        self.assertTrue(output['needs_additional_image'])


if __name__ == '__main__':
    unittest.main()
