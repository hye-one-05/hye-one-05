"""Absence language must never be converted into positive allergen evidence."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes.evidence import check_observation, has_negative_declaration
from eyes.personalization import Profile, describe


def row(text, y=0, x=0, width=500):
    return {'id': f'{x}-{y}', 'text': text, 'confidence': .99,
            'polygon': [[x, y], [x + width, y], [x + width, y + 24], [x, y + 24]]}


def observation(text, material='우유', kind='CONTAINS'):
    missing = {'status': 'not_visible', 'value': None, 'evidence_text': None}
    return {'product_name': copy.deepcopy(missing), 'net_quantity': copy.deepcopy(missing),
            'ingredients': copy.deepcopy(missing), 'allergen_label_status': 'partly_readable',
            'allergen_declarations': [{'allergen': material, 'kind': kind, 'evidence_text': text}],
            'sugar': {'status': 'not_visible', 'value_g': None, 'basis': None, 'evidence_text': None},
            'variant_ambiguous': False}


class NegativeDeclarationEvidenceTests(unittest.TestCase):
    def test_heading_cannot_turn_explicit_absence_into_contains(self):
        for text in ['우유 성분이 없습니다', '우유가 들어 있지 않습니다', '우유는 불검출',
                     '우유 미사용', '우유가 없습니다', '우유 성분 없음', '우유는 미검출',
                     '우유가 포함되지 않았습니다', '우유를 사용하지 않습니다',
                     '우유가 검출되지 않았습니다', '우유가 들어가지 않았습니다']:
            with self.subTest(text=text):
                self.assertTrue(has_negative_declaration(text))
                verified = check_observation(observation(text),
                                             {'lines': [row('알레르기 성분'), row(text, 40)]}, 'test')
                self.assertEqual(verified['allergens'], [])
                self.assertEqual(verified['evidence'][0]['status'], 'CONFLICT')

    def test_negative_exact_quote_without_heading_also_abstains(self):
        for text in ['우유 미함유', '우유 함유하지 않음', '우유 불포함',
                     '우유 무첨가', '우유 혼입 가능성이 없습니다', '우유 함유되어 있지 않습니다']:
            with self.subTest(text=text):
                self.assertEqual(check_observation(observation(text), {'lines': [row(text)]}, 'test')['allergens'], [])

    def test_pure_summary_list_and_aliases_remain_positive(self):
        for text, material in [('우유, 밀', '우유'), ('밀, 우유, 대두', '밀'),
                               ('계란, 우유', '달걀'), ('조개류(굴, 전복, 홍합), 우유', '우유')]:
            with self.subTest(text=text):
                verified = check_observation(observation(text, material),
                                             {'lines': [row('알러지 성분'), row(text, 40)]}, 'test')
                self.assertEqual(verified['allergens'], [{'allergen': material, 'kind': 'CONTAINS'}])

    def test_same_line_summary_heading_still_supports_list(self):
        text = '알레르기 유발물질: 밀, 우유'
        self.assertEqual(check_observation(observation(text), {'lines': [row(text)]}, 'test')['allergens'],
                         [{'allergen': '우유', 'kind': 'CONTAINS'}])

    def test_explicit_contains_and_precaution_remain_distinct(self):
        for text, kind in [('우유, 밀 함유', 'CONTAINS'),
                           ('우유 혼입 가능', 'MAY_CONTAIN'),
                           ('우유를 사용한 제품과 같은 제조시설에서 제조', 'MAY_CONTAIN')]:
            with self.subTest(text=text):
                self.assertFalse(has_negative_declaration(text))
                self.assertEqual(check_observation(observation(text, kind=kind), {'lines': [row(text)]}, 'test')['allergens'],
                                 [{'allergen': '우유', 'kind': kind}])

    def test_unclassified_prose_under_heading_does_not_supply_list(self):
        for text in ['우유 관련 문의는 제조사로 연락해 주세요', '우유에 대한 정보는 별도 확인',
                     '우유 검사를 진행했습니다']:
            with self.subTest(text=text):
                self.assertEqual(check_observation(observation(text),
                                                  {'lines': [row('알레르기 성분'), row(text, 40)]}, 'test')['allergens'], [])

    def test_absence_is_unknown_not_not_declared_or_safety(self):
        text = '우유 성분이 없습니다'
        verified = check_observation(observation(text), {'lines': [row('알레르기 성분'), row(text, 40)]}, 'test')
        output = describe([verified], Profile(allergens=['우유']))
        self.assertEqual(output['allergen_results'], [{'allergen': '우유', 'decision': 'UNKNOWN'}])
        self.assertTrue(output['needs_additional_image'])
        self.assertNotIn('안전합니다', output['speech'])

    def test_conflicting_positive_and_negative_phrase_is_not_positive(self):
        text = '우유 함유라고 적혀 있으나 우유가 없습니다'
        self.assertEqual(check_observation(observation(text), {'lines': [row(text)]}, 'test')['allergens'], [])

    def test_legacy_ingredient_paragraph_cannot_bypass_negative_guard(self):
        for text in ['우유, 미사용', '우유, 성분이 없습니다']:
            with self.subTest(text=text):
                candidate = observation(text)
                candidate['allergen_declarations'] = []
                candidate['ingredients'] = {'status': 'visible', 'value': text, 'evidence_text': text}
                before = copy.deepcopy(candidate)
                verified = check_observation(candidate, {'lines': [row('원재료명'), row(text, 40)]}, 'test')
                self.assertEqual(verified['allergens'], [])
                self.assertIsNone(verified['values']['ingredients'])
                self.assertEqual(candidate, before)
                output = describe([verified], Profile(allergens=['우유'], avoid_ingredients=['우유']))
                self.assertEqual(output['allergen_results'][0]['decision'], 'UNKNOWN')
                self.assertEqual(output['avoid_results'][0]['decision'], 'UNKNOWN')

    def test_explicit_ingredient_mention_cannot_bypass_negative_guard(self):
        text = '우유, 미사용'
        candidate = observation(text)
        candidate['allergen_declarations'] = []
        candidate['ingredient_mentions'] = [{'ingredient_text': '우유', 'source_kind': 'ingredient_table',
                                             'evidence_text': text, 'percent': None}]
        # Even a decontextualized OCR token on another row must not erase the
        # explicit negation in the model-proposed evidence quote.
        verified = check_observation(candidate, {'lines': [row('원재료명'), row('우유', 40), row(text, 80)]}, 'test')
        self.assertEqual(verified['allergens'], [])


if __name__ == '__main__':
    unittest.main()
