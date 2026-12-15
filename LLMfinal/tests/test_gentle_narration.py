"""Result guidance stays specific, grounded, and usable without seeing text."""
import copy
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes.camera_guidance import inspect_frame
from eyes.narration import capture_copy, refine
from eyes.personalization import Profile


def result(**changes):
    value = {'source_mode': 'label', 'product_name': '시험 상품',
             'allergen_results': [], 'avoid_results': [], 'sugar': None,
             'needs_additional_image': True, 'requested_region': '원재료·알레르기 표시'}
    value.update(changes)
    return value


def fact():
    return {'image_id': 'synthetic', 'ocr': {'lines': []}, 'verified': {'values': {}}}


class GuidedNarrationTests(unittest.TestCase):
    def speak(self, value, profile=None, twice=False):
        return refine(value, profile or Profile(), [fact(), fact()] if twice else [fact()])

    def test_only_missing_nutrition_requests_the_table_and_its_basis(self):
        output = self.speak(result(requested_region='영양성분표의 당류와 기준량'),
                            Profile(sugar_limit_g_per_100g=10))
        hint = output['next_capture_instruction']
        for text in ['영양성분표', '당류가 적힌 줄', '표 윗부분']:
            self.assertIn(text, hint)
        self.assertNotIn('원재료명', hint)

    def test_missing_name_only_requests_the_front_and_size(self):
        output = self.speak(result(product_name=None, requested_region='제품명과 용량'))
        for text in ['앞면', '제품명', 'g 또는 mL', '고정']:
            self.assertIn(text, output['next_capture_instruction'])

    def test_uncertainty_once_and_missing_allergen_takes_priority(self):
        value = result(allergen_results=[{'allergen': '우유', 'decision': 'CONTAINS'},
                                         {'allergen': '땅콩', 'decision': 'UNKNOWN'}],
                       requested_region='영양성분표와 원재료·알레르기 표시')
        before = copy.deepcopy(value['allergen_results'])
        output = self.speak(value, Profile(allergens=['우유', '땅콩'], sugar_limit_g_per_100g=10))
        self.assertEqual(output['allergen_results'], before)
        self.assertEqual(output['speech'].count('주의해 주세요'), 1)
        self.assertLess(output['speech'].index('함유 표시'), output['speech'].index('주의해 주세요'))
        self.assertIn('뒷면이나 옆면', output['next_capture_instruction'])
        self.assertNotIn('영양성분표', output['next_capture_instruction'])

    def test_ambiguous_variant_requests_literal_front_identity(self):
        output = self.speak(result(variant_ambiguous=True))
        self.assertIn('앞면', output['next_capture_instruction'])
        self.assertIn('맛', output['next_capture_instruction'])
        self.assertIn('용량', output['next_capture_instruction'])

    def test_complete_result_does_not_request_an_unnecessary_photo(self):
        output = self.speak(result(needs_additional_image=False, requested_region=None))
        self.assertIsNone(output['next_capture_instruction'])
        self.assertNotIn('카메라', output['speech'])

    def test_second_photo_does_not_promise_an_unavailable_third_capture(self):
        output = self.speak(result(), twice=True)
        self.assertIn('추가 사진까지 확인했어요', output['next_capture_instruction'])
        self.assertIn('제조사', output['next_capture_instruction'])
        self.assertNotIn('카메라에 비춰', output['next_capture_instruction'])

    def test_candidate_guidance_keeps_selection_before_confirmation(self):
        output = capture_copy({'front_candidates': [{'id': 'synthetic-candidate'}],
                               'catalog_lookup': {'status': 'not_found'}})
        self.assertIn('상품 후보', output['speech'])
        self.assertNotIn('상품을 확인했습니다', output['speech'])
        self.assertIn('후보에서 맛과 용량이 같은 상품을 선택', output['speech'])
        self.assertNotIn('함유 표시', output['speech'])
        self.assertEqual(output['identification_status'], 'candidates')

    def test_unreadable_front_is_not_described_as_database_absence(self):
        output = capture_copy({'catalog_lookup': {'status': 'not_found', 'resolution': 'recognition_failed'}})
        self.assertIn('아직 사진에서 상품 글자를 읽지 못했어요', output['speech'])
        self.assertIn('앞면', output['speech'])
        self.assertIn('가로', output['speech'])
        self.assertIn('잠시 멈춰', output['speech'])
        self.assertNotIn('현재 상품 DB', output['speech'])

    def test_database_absence_keeps_known_identity_and_back_label_request(self):
        output = capture_copy({'catalog_lookup': {'status': 'not_found', 'resolution': 'catalog_not_found',
                               'recognized_identity': {'name': '가상 상품', 'quantity': '80g'}}})
        self.assertEqual((output['product_name'], output['net_quantity']), ('가상 상품', '80g'))
        self.assertIn('현재 상품 DB에 일치하는 정보가 없어요', output['speech'])
        self.assertIn('뒷면이나 옆면', output['speech'])

    def test_known_ratio_is_not_lost_to_friendlier_guidance(self):
        output = self.speak(result(allergen_results=[{'allergen': '땅콩', 'decision': 'CONTAINS',
                            'source_kind': 'composition_statement', 'ingredient_text': '볶음땅콩분태', 'percent': 12.5}]))
        self.assertIn('볶음땅콩분태', output['speech'])
        self.assertIn('12.5퍼센트', output['speech'])
        for text in ['안전합니다', '먹어도', '질문해 주세요']:
            self.assertNotIn(text, output['speech'])


class GuidedFrameTests(unittest.TestCase):
    def frame(self, lines, additional=False):
        image = io.BytesIO()
        Image.new('RGB', (640, 480), 'gray').save(image, format='PNG')
        with patch('eyes.camera_guidance.read_image', return_value={'lines': lines}):
            return inspect_frame(image.getvalue(), additional)

    def test_unreadable_frame_gives_ordered_orientation_and_distance_actions(self):
        output = self.frame([])
        self.assertFalse(output['ready'])
        for text in ['먼저', '카메라를 향하도록', '조금씩 가까이', '잠시 멈춰']:
            self.assertIn(text, output['message'])
        self.assertNotIn('allergen_results', output)

    def test_ready_frame_does_not_claim_the_whole_label_has_been_read(self):
        def line(text, y):
            return {'id': str(y), 'text': text, 'confidence': .99,
                    'polygon': [[80, y], [400, y], [400, y+24], [80, y+24]]}
        output = self.frame([line('원재료명', 60), line('우유, 밀 함유', 100)], True)
        self.assertTrue(output['ready'])
        self.assertIn('일부를 읽었어요', output['message'])
        self.assertIn('그대로 고정', output['message'])
        self.assertNotIn('상품을 확인했습니다', output['message'])

    def test_edge_guidance_does_not_assume_camera_mirroring_or_body_direction(self):
        line = {'id': 'edge', 'text': '상품명', 'confidence': .99,
                'polygon': [[0, 60], [320, 60], [320, 84], [0, 84]]}
        output = self.frame([line])
        self.assertEqual(output['code'], 'text_edge')
        self.assertFalse(output['ready'])
        for text in ['화면 왼쪽', '카메라는 고정', '화면 오른쪽']:
            self.assertIn(text, output['message'])
        for text in ['몸을 오른쪽', '몸을 왼쪽', '카메라를 오른쪽', '카메라를 왼쪽']:
            self.assertNotIn(text, output['message'])



if __name__ == '__main__':
    unittest.main()
