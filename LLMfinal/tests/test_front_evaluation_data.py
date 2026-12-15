"""Evaluation validity: frozen selection and source download boundaries."""
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from prepare_front_evaluation import family_key, public_url, image_properties, select, near_duplicate, color_thumbnail


class EvaluationDataTests(unittest.TestCase):
    def test_known_flavour_quantity_families_stay_together(self):
        self.assertEqual(family_key('꼬북칩 콘스프맛 160g'), family_key('꼬북칩 스윗시나몬맛'))
        self.assertEqual(family_key('포카칩 오리지널'), family_key('포카칩어니언맛'))
        self.assertEqual(family_key('도도한나초'), family_key('도도한 나쵸 치즈맛'))

    def test_only_source_image_host_and_path_are_allowed(self):
        self.assertEqual(public_url('http://www.haccp.or.kr/fresh/prdimg/a.jpg'),
                         'https://www.haccp.or.kr/fresh/prdimg/a.jpg')
        for url in ['https://haccp.or.kr.evil.test/fresh/prdimg/a.jpg',
                    'https://user:password@www.haccp.or.kr/fresh/prdimg/a.jpg',
                    'https://www.haccp.or.kr/fresh/prdimg/a.jpg?serviceKey=secret',
                    'file:///fresh/prdimg/a.jpg', 'https://www.haccp.or.kr/api/key',
                    'https://www.haccp.or.kr:1234/fresh/prdimg/a.jpg']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                public_url(url)

    def test_nonimages_and_tiny_files_are_not_eligible(self):
        with self.assertRaises(OSError):
            image_properties(b'<html>error</html>')
        output = io.BytesIO()
        Image.new('RGB', (30, 300), 'white').save(output, 'PNG')
        with self.assertRaises(ValueError):
            image_properties(output.getvalue())

    def test_same_shape_with_different_color_is_not_a_duplicate(self):
        with tempfile.TemporaryDirectory() as folder, patch('prepare_front_evaluation.ROOT', Path(folder)):
            Image.new('RGB', (100, 100), 'red').save(Path(folder) / 'red.png')
            Image.new('RGB', (100, 100), 'blue').save(Path(folder) / 'blue.png')
            color_thumbnail.cache_clear()
            self.assertFalse(near_duplicate({'difference_hash': '0', 'path': 'red.png'},
                                            {'difference_hash': '0', 'path': 'blue.png'}))
            self.assertTrue(near_duplicate({'difference_hash': '0', 'path': 'red.png'},
                                           {'difference_hash': '0', 'path': 'red.png'}))
            color_thumbnail.cache_clear()

    def protocol(self):
        products, photos = [], []
        hashes = ['0000000000000000', 'ffffffffffffffff', 'aaaaaaaaaaaaaaaa', '5555555555555555',
                  '3333333333333333', 'cccccccccccccccc']
        for i in range(6):
            products.append({'product_id': str(i), 'name': f'상품{i}', 'category': 'snack',
                             'family_group': str(i), 'front_url': f'url{i}', 'selection_rank': str(i),
                             'known_development_family': i == 0})
            photos.append({'product_id': str(i), 'status': 'available', 'path': f'photo{i}',
                           'image_sha256': f'sha{i}', 'difference_hash': hashes[i], 'width': 300, 'height': 400})
        return {'universe': products, 'known_image_sha256': [], 'categories': ['snack'],
                'development_target_per_category': 1, 'evaluation_target_per_category': 2}, {'results': photos}

    def test_selection_is_deterministic_and_does_not_use_predictions(self):
        protocol, availability = self.protocol()
        a = select(protocol, availability)
        availability['results'].reverse()
        b = select(protocol, availability)
        self.assertEqual(a, b)
        self.assertEqual([x['product_id'] for x in a['cases']], ['1', '2', '3'])
        self.assertTrue(a['selection_before_inference'])
        self.assertEqual(a['recognition_runs'], 0)

    def test_exact_duplicate_in_known_family_is_excluded(self):
        protocol, availability = self.protocol()
        availability['results'][1]['image_sha256'] = 'sha0'
        data = select(protocol, availability)
        self.assertNotIn('1', [x['product_id'] for x in data['cases']])

    def test_same_family_does_not_cross_development_and_evaluation(self):
        protocol, availability = self.protocol()
        protocol['universe'][2]['family_group'] = '1'
        cases = select(protocol, availability)['cases']
        self.assertNotIn('2', [x['product_id'] for x in cases])
        dev = {x['leakage_component'] for x in cases if x['split'] == 'new_development'}
        test = {x['leakage_component'] for x in cases if x['split'] == 'frozen_evaluation'}
        self.assertFalse(dev & test)


if __name__ == '__main__':
    unittest.main()
