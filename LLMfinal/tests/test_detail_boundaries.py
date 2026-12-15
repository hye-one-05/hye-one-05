import copy
import unittest
from eyes.ocr import mark_detail_boundaries


def line(pass_id, left, right):
    return {'id': 'D001', 'text': '제품명 일부', 'pass_id': pass_id,
            'polygon': [[left, 100], [right, 100], [right, 120], [left, 120]]}


class DetailBoundaryTests(unittest.TestCase):
    def test_interior_edge_marks_truncated_text_without_changing_ocr(self):
        rows = [line('detail_0', 400, 889), line('detail_1', 596, 1000)]
        before = copy.deepcopy(rows)
        output = mark_detail_boundaries(rows, (1485, 952))
        self.assertTrue(output[0]['partial_right'])
        self.assertTrue(output[1]['partial_left'])
        self.assertEqual(rows, before)
        self.assertEqual(output[0]['text'], rows[0]['text'])

    def test_whole_image_border_and_base_pass_do_not_imply_truncation(self):
        rows = [line('detail_0', 0, 400), line('detail_1', 1000, 1485), line('base', 400, 890)]
        self.assertTrue(all(not any(key.startswith('partial_') for key in row)
                            for row in mark_detail_boundaries(rows, (1485, 952))))


if __name__ == '__main__':
    unittest.main()
