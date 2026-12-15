"""Region geometry and retention checks with mocked OCR only."""
import copy
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw, UnidentifiedImageError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes import ocr
from eyes.privacy import retention_scope, write_cache


def picture(size=(1000, 800)):
    image = Image.new('RGB', size, 'white')
    ImageDraw.Draw(image).rectangle((100,160,399,559), fill='red')
    stream = io.BytesIO()
    image.save(stream, 'PNG')
    return stream.getvalue()


def reading(polygon=None, cached=False):
    return {'engine': 'mock', 'cache_hit': cached, 'lines': [
        {'id': 'L001', 'text': '땅콩 혼입가능', 'confidence': .99,
         'polygon': polygon or [[90,120],[270,120],[270,180],[90,180]]}]}


class RegionOCRTests(unittest.TestCase):
    def test_warning_rows_supplement_native_ocr_with_separate_provenance(self):
        data=picture();region={'kind':'allergen','box':[100,200,400,700]}
        row={'id':'RR-test','pass_id':'rows-test','text':'땅콩 혼입가능','confidence':.99,
             'polygon':[[120,250],[350,250],[350,270],[120,270]]}
        extra={'lines':[row],'partial_lines':[],'cache_hit':True}
        before=copy.deepcopy(extra)
        with patch.object(ocr,'read_image',return_value=reading(cached=True)), \
             patch('eyes.allergen_rows.read_region_rows',return_value=extra) as rows:
            result=ocr.read_regions(data,[region])
        rows.assert_called_once_with(data,[region])
        self.assertIn(row,result['lines'])
        self.assertEqual(len(result['lines']),2)
        self.assertEqual(extra,before)
        self.assertTrue(result['cache_hit'])

    def test_nutrition_regions_do_not_run_warning_row_recognizer(self):
        with patch.object(ocr,'read_image',return_value=reading()), \
             patch('eyes.allergen_rows.read_region_rows',side_effect=AssertionError('not an allergen panel')):
            result=ocr.read_regions(picture(),[{'kind':'nutrition','box':[100,200,400,700]}])
        self.assertIsNone(result['row_recovery'])

    def test_crops_and_maps_coordinates_without_changing_input_or_cached_rows(self):
        data = picture()
        before = hashlib.sha256(data).hexdigest()
        regions = [{'box': [100,200,400,700]}]
        original_regions = copy.deepcopy(regions)
        raw = reading()
        original_raw = copy.deepcopy(raw)
        def reader(crop):
            with Image.open(io.BytesIO(crop)) as image:
                self.assertEqual(image.size, (900,1200))
                self.assertEqual(image.getpixel((0,0)), (255,0,0))
            return raw
        with patch.object(ocr, 'read_image', side_effect=reader) as read:
            result = ocr.read_regions(data, regions)
        read.assert_called_once()
        self.assertEqual(result['lines'][0]['polygon'], [[130,200],[190,200],[190,220],[130,220]])
        self.assertEqual(result['regions'][0]['crop_box'], [100,160,400,560])
        self.assertEqual(result['regions'][0]['scale'], 3)
        self.assertEqual(result['coordinate_space'], 'normalized_input_pixels')
        self.assertEqual(regions, original_regions)
        self.assertEqual(raw, original_raw)
        self.assertEqual(hashlib.sha256(data).hexdigest(), before)

    def test_long_edge_cap_preserves_aspect_and_actual_resized_coordinate_factors(self):
        def reader(crop):
            with Image.open(io.BytesIO(crop)) as image:
                self.assertEqual(image.size, (1280,995))
            return reading([[0,0],[1280,0],[1280,995],[0,995]])
        with patch.object(ocr, 'read_image', side_effect=reader):
            result = ocr.read_regions(picture((1000,777)), [{'box':[0,0,1000,1000]}])
        self.assertEqual(result['lines'][0]['polygon'], [[0,0],[1000,0],[1000,777],[0,777]])

    def test_region_line_ids_and_passes_are_distinct_and_cache_hit_is_aggregated(self):
        regions = [{'box':[100,200,400,700]}, {'box':[500,200,800,700]}]
        raw = reading(cached=True)
        with patch.object(ocr, 'read_image', side_effect=[raw,reading(cached=False)]):
            mixed = ocr.read_regions(picture(), regions)
        self.assertFalse(mixed['cache_hit'])
        self.assertEqual(len({line['id'] for line in mixed['lines']}), 2)
        self.assertEqual(len({line['pass_id'] for line in mixed['lines']}), 2)
        with patch.object(ocr, 'read_image', return_value=raw):
            cached = ocr.read_regions(picture(), regions)
        self.assertTrue(cached['cache_hit'])
        self.assertEqual([x['id'] for x in mixed['lines']], [x['id'] for x in cached['lines']])

    def test_duplicate_pixel_crops_are_read_only_once(self):
        with patch.object(ocr, 'read_image', return_value=reading()) as reader:
            result = ocr.read_regions(picture(), [{'box':[100,200,400,700]}, {'box':[100,200,400,700]}])
        reader.assert_called_once()
        self.assertEqual(len(result['regions']), 1)

    def test_only_interior_crop_boundaries_mark_partial_lines(self):
        raw = reading([[0,0],[1280,0],[1280,1280],[0,1280]])
        with patch.object(ocr, 'read_image', return_value=raw):
            interior = ocr.read_regions(picture((1000,1000)), [{'box':[100,100,900,900]}])
            whole = ocr.read_regions(picture((1000,1000)), [{'box':[0,0,1000,1000]}])
        for side in ('left','right','top','bottom'):
            self.assertTrue(interior['partial_lines'][0]['partial_'+side])
            self.assertFalse(whole['lines'][0].get('partial_'+side, False))
        self.assertEqual(interior['lines'], [])
        self.assertEqual(whole['partial_lines'], [])

    def test_only_whole_lines_enter_food_evidence_and_fragments_stay_separate(self):
        raw = reading()
        raw['lines'][0].update(text='우유 함유', partial_left=True)
        complete = copy.deepcopy(raw['lines'][0])
        complete.update(id='L002', text='땅콩 혼입가능', partial_left=False)
        raw['lines'].append(complete)
        original = copy.deepcopy(raw)
        with patch.object(ocr, 'read_image', return_value=raw):
            result = ocr.read_regions(picture(), [{'box':[100,200,400,700]}])
        self.assertEqual([line['text'] for line in result['lines']], ['땅콩 혼입가능'])
        self.assertEqual([line['text'] for line in result['partial_lines']], ['우유 함유'])
        self.assertEqual(len({line['id'] for line in result['lines']+result['partial_lines']}), 2)
        self.assertEqual(raw, original)

    def test_region_validation_finishes_before_any_ocr(self):
        invalid = [None, {}, 'box', [{'box':[0,0,1000,1000]}]*3,
                   [{'box':[0,0,100]}], [{'box':[True,0,100,100]}],
                   [{'box':[float('nan'),0,100,100]}], [{'box':[0,0,float('inf'),100]}],
                   [{'box':[-1,0,100,100]}], [{'box':[0,0,1001,100]}], [{'box':[0,0,10**1000,100]}],
                   [{'box':[100,0,50,100]}], [{'box':[0,100,100,100]}],
                   [{'box':[0,0,1,1]}], [{'box':[0,0,100,100]}, {'box':[1,1,2,2]}]]
        with patch.object(ocr, 'read_image') as reader:
            for regions in invalid:
                with self.subTest(regions=regions), self.assertRaises(ValueError):
                    ocr.read_regions(picture(), regions)
        reader.assert_not_called()

    def test_empty_regions_are_a_no_op_and_invalid_image_never_reaches_ocr(self):
        with patch.object(ocr, 'read_image') as reader:
            result = ocr.read_regions(b'not an image', [])
            self.assertEqual(result['lines'], [])
            self.assertEqual(result['regions'], [])
            with self.assertRaises(UnidentifiedImageError):
                ocr.read_regions(b'not an image', [{'box':[0,0,1000,1000]}])
        reader.assert_not_called()

    def test_ocr_failure_is_not_swallowed_or_returned_as_partial_success(self):
        with patch.object(ocr, 'read_image', side_effect=[reading(),RuntimeError('OCR failure')]):
            with self.assertRaisesRegex(RuntimeError, 'OCR failure'):
                ocr.read_regions(picture(), [{'box':[100,200,400,700]}, {'box':[500,200,800,700]}])

    def test_guest_and_persistent_cache_policies_reach_the_existing_reader_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            cached = Path(folder) / 'ocr.json'
            crop_bytes = []
            def reader(_data, detailed=False, *, cache=True):
                crop_bytes.append(_data)
                self.assertTrue(cache)
                hit = cached.exists()
                write_cache(cached, 'mock extracted text')
                return reading(cached=hit)
            with patch.object(ocr, 'read_image', side_effect=reader):
                with retention_scope(False):
                    self.assertFalse(ocr.read_regions(picture(), [{'box':[100,200,400,700]}])['cache_hit'])
                    self.assertFalse(cached.exists())
                with retention_scope(True):
                    self.assertFalse(ocr.read_regions(picture(), [{'box':[100,200,400,700]}])['cache_hit'])
                    self.assertTrue(ocr.read_regions(picture(), [{'box':[100,200,400,700]}])['cache_hit'])
                self.assertTrue(cached.exists())
            self.assertEqual(crop_bytes[0], crop_bytes[1])
            self.assertEqual(crop_bytes[1], crop_bytes[2])


if __name__ == '__main__':
    unittest.main()
