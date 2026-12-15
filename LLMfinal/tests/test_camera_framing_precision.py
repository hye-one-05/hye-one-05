"""Framing cues must not promote arbitrary text to automatic food recognition."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes import camera_guidance


def row(text, x=80, y=70, width=300, height=26):
    return {'id': text, 'text': text, 'confidence': .99,
            'polygon': [[x,y], [x+width,y], [x+width,y+height], [x,y+height]]}


class FramingPrecisionTests(unittest.TestCase):
    def check(self, rows, additional=False):
        stream = io.BytesIO()
        Image.new('RGB', (640,480), 'gray').save(stream, 'PNG')
        with patch.object(camera_guidance, 'read_image', return_value={'lines': rows}):
            return camera_guidance.inspect_frame(stream.getvalue(), additional)

    def test_each_edge_reports_camera_image_direction(self):
        cases = [('left', 0, 70, '오른쪽'), ('right', 340, 70, '왼쪽'),
                 ('top', 80, 0, '아래쪽'), ('bottom', 80, 454, '위쪽')]
        for edge,x,y,direction in cases:
            with self.subTest(edge=edge):
                result = self.check([row('테스트과자',x=x,y=y)])
                self.assertFalse(result['ready'])
                self.assertEqual(result['clipped_edges'], [edge])
                self.assertEqual(result['coordinate_space'], 'unmirrored_camera_pixels')
                self.assertIn('카메라는 고정', result['message'])
                self.assertIn('화면 '+direction, result['message'])

    def test_opposite_edges_request_distance_without_contradictory_moves(self):
        result = self.check([row('테스트과자',x=0,width=640)])
        self.assertEqual(result['clipped_edges'], ['left','right'])
        self.assertIn('조금 멀리', result['message'])
        self.assertNotIn('화면 오른쪽', result['message'])
        self.assertNotIn('화면 왼쪽', result['message'])

    def test_corner_requests_two_preview_relative_directions(self):
        result = self.check([row('테스트과자',x=0,y=0)])
        self.assertEqual(result['clipped_edges'], ['left','top'])
        self.assertIn('화면 오른쪽과 아래쪽', result['message'])

    def test_arbitrary_two_lines_never_enable_front_auto_capture(self):
        result = self.check([row('오늘의 행사'), row('즐거운 쇼핑',y=110)])
        self.assertEqual(result['code'], 'need_identity')
        self.assertFalse(result['ready'])
        self.assertIn('직접 촬영', result['message'])

    def test_product_name_and_quantity_are_only_framing_cues(self):
        result = self.check([row('테스트과자 치즈맛'), row('80g',y=110)])
        self.assertTrue(result['ready'])
        self.assertEqual(result['readiness_scope'], 'framing_only')
        self.assertNotIn('product_name', result)
        self.assertNotIn('allergen_results', result)

    def test_quantity_without_product_name_does_not_enable_front_auto_capture(self):
        result = self.check([row('80g'), row('100g',y=110)])
        self.assertFalse(result['ready'])

    def test_label_headings_without_content_do_not_enable_auto_capture(self):
        result = self.check([row('원재료명'), row('알레르기 정보',y=110)], True)
        self.assertEqual(result['code'], 'need_label_details')
        self.assertFalse(result['ready'])

    def test_label_contents_remain_eligible_without_identity_or_nutrition(self):
        result = self.check([row('원재료명'), row('정제수, 설탕',y=110)], True)
        self.assertTrue(result['ready'])


if __name__ == '__main__':
    unittest.main()
