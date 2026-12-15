import unittest
from scripts.compare_vlm_visual_contribution import request_body, score_alternatives, single_basis


class VisualContributionTests(unittest.TestCase):
    def test_only_input_difference_is_image_and_ocr_is_not_truncated(self):
        evidence = {'lines': [{'id': 'L1', 'text': '표시문구' * 4000}]}
        c = request_body(b'image', evidence, True)
        d = request_body(b'image', evidence, False)
        self.assertEqual(c['systemInstruction'], d['systemInstruction'])
        self.assertEqual(c['generationConfig'], d['generationConfig'])
        cp = c['contents'][0]['parts']
        dp = d['contents'][0]['parts']
        self.assertEqual(cp[:-1], dp)
        self.assertGreater(len(dp[0]['text']), 16000)

    def test_mixed_columns_are_not_a_correct_pair(self):
        self.assertIsNone(single_basis('1개(42g)당 / 총내용량210g당'))
        self.assertEqual(single_basis('총내용량210g(42g×5개)당'), (210, 'g'))

    def test_volume_case_and_same_column_pair(self):
        self.assertEqual(single_basis('350 mL당'), (350, 'ml'))
        profile = {'allergens': [], 'sugar_limit_g_per_100g': 10}
        reference = {'allergens': {}, 'sugar': {'value_g': 4, 'basis_amount': 350, 'basis_unit': 'mL'},
                     'sugar_scoreable': True}
        output = {'allergen_results': [], 'sugar': {'value_g': 4, 'basis': '350mL당'}, 'speech': '당류 4그램'}
        self.assertEqual(score_alternatives(output, reference, profile)['known_sugar_recalled'], 1)

    def test_valid_alternates_do_not_allow_cross_column_value(self):
        profile = {'allergens': [], 'sugar_limit_g_per_100g': 10}
        a = {'value_g': 2, 'basis_amount': 42, 'basis_unit': 'g'}
        b = {'value_g': 10, 'basis_amount': 210, 'basis_unit': 'g'}
        reference = {'allergens': {}, 'sugar': a, 'sugar_alternatives': [a, b]}
        for basis, expected in [('42g당', 0), ('210g당', 1), ('42g당 / 210g당', 0)]:
            output = {'allergen_results': [], 'sugar': {'value_g': 10, 'basis': basis}, 'speech': '당류 10그램'}
            self.assertEqual(score_alternatives(output, reference, profile)['known_sugar_recalled'], expected)


if __name__ == '__main__':
    unittest.main()
