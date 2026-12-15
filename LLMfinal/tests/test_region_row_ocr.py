"""Geometric row OCR tests. Recognition is mocked; synthetic glyphs are not read."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image,ImageDraw

from eyes import allergen_rows as candidate
from eyes.privacy import retention_scope


def picture(edge=False,dark=False):
    image=Image.new('RGB',(200,140),'black' if dark else 'white');draw=ImageDraw.Draw(image)
    for y in (40,60,80):
        for x in range(40,150,12):draw.rectangle((x,y,x+5,y+8),fill='black')
    if edge:draw.rectangle((20,60,25,68),fill='black')
    stream=io.BytesIO();image.save(stream,'PNG');return stream.getvalue()

class RegionRowsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.local=patch.object(candidate,'LOCAL',Path(self.temp.name));self.local.start();self.addCleanup(self.local.stop)
        self.reader=patch.object(candidate,'_load_recognizer');self.mock=self.reader.start();self.addCleanup(self.reader.stop)
        self.mock.return_value.predict.side_effect=lambda input,batch_size:[{'rec_text':'mock row','rec_score':.98} for _ in input]

    def test_coordinates_brightness_anchor_and_cache(self):
        data=picture();before=hashlib.sha256(data).hexdigest();region=[{'box':[100,100,900,900]}]
        result=candidate.read_region_rows(data,region)
        self.assertEqual(len(result['lines']),3);self.assertFalse(result['partial_lines'])
        self.assertEqual(result['regions'][0]['box'],[20,14,180,126])
        self.assertEqual(result['regions'][0]['anchor_height'],11)
        self.assertEqual(result['lines'][0]['polygon'],[[20,39],[180,39],[180,50],[20,50]])
        self.assertEqual(self.mock.return_value.predict.call_args.kwargs['batch_size'],4)
        self.assertTrue(candidate.read_region_rows(data,region)['cache_hit'])
        self.mock.assert_called_once();self.assertEqual(hashlib.sha256(data).hexdigest(),before)

    def test_clipped_glyph_row_is_diagnostic_only(self):
        result=candidate.read_region_rows(picture(edge=True),[{'box':[100,100,900,900]}])
        self.assertEqual(len(result['lines']),2);self.assertEqual(len(result['partial_lines']),1)
        self.assertTrue(result['partial_lines'][0]['partial_left'])

    def test_guest_does_not_write_and_duplicate_roi_is_read_once(self):
        with retention_scope(False):
            result=candidate.read_region_rows(picture(),[{'box':[100,100,900,900]}]*2)
        self.assertEqual(len(result['regions']),1);self.assertEqual(len(result['lines']),3)
        self.assertFalse(list(Path(self.temp.name).rglob('*.json')))

    def test_only_partial_rows_yield_no_fact_lines(self):
        windows=[{'box':[20,59,180,70],'anchor':'','region_index':0}]
        with patch.object(candidate,'warning_windows',return_value=windows):
            result=candidate.read_region_rows(picture(edge=True),[{'box':[100,100,900,900]}])
        self.assertFalse(result['lines']);self.assertEqual(len(result['partial_lines']),1)

    def test_small_stroke_fragments_do_not_lower_glyph_height(self):
        image=Image.open(io.BytesIO(picture()));draw=ImageDraw.Draw(image)
        for y in (100,110,120):
            for x in range(40,160,6):draw.rectangle((x,y,x+2,y+3),fill='black')
        stream=io.BytesIO();image.save(stream,'PNG')
        result=candidate.read_region_rows(stream.getvalue(),[{'box':[100,100,900,900]}])
        self.assertEqual(result['regions'][0]['anchor_height'],11)

    def test_interior_table_divider_rejects_whole_row_recognition(self):
        image=Image.open(io.BytesIO(picture()));draw=ImageDraw.Draw(image)
        draw.line((100,14,100,125),fill='black',width=2)
        stream=io.BytesIO();image.save(stream,'PNG')
        result=candidate.read_region_rows(stream.getvalue(),[{'box':[100,100,900,900]}])
        self.assertFalse(result['lines']);self.assertFalse(result['regions'])
        self.mock.assert_not_called()

    def test_outer_panel_borders_do_not_reject_complete_rows(self):
        image=Image.open(io.BytesIO(picture()));draw=ImageDraw.Draw(image)
        for x in (20,179):draw.line((x,14,x,125),fill='black',width=2)
        stream=io.BytesIO();image.save(stream,'PNG')
        result=candidate.read_region_rows(stream.getvalue(),[{'box':[100,100,900,900]}])
        self.assertEqual(len(result['lines']),3);self.assertFalse(result['partial_lines'])

    def test_invalid_regions_fail_before_recognizer(self):
        for regions in ([{'box':[0,0,900,900]},{'box':[10,10,float('nan'),900]}],
                        [{'box':[0,0,1,1000]}],[{'box':[100,0,0,1000]}],[{'box':[True,0,900,900]}], [{}]*3):
            with self.subTest(regions=regions),self.assertRaises(ValueError):candidate.read_region_rows(picture(),regions)
        self.mock.assert_not_called()

    def test_dark_or_empty_panel_does_not_run_recognition(self):
        self.assertFalse(candidate.read_region_rows(picture(dark=True),[{'box':[0,0,1000,1000]}])['lines'])
        self.mock.assert_not_called()

    def test_failure_is_not_cached(self):
        self.mock.return_value.predict.side_effect=RuntimeError('recognizer unavailable')
        with self.assertRaises(RuntimeError):candidate.read_region_rows(picture(),[{'box':[100,100,900,900]}])
        self.assertFalse(list(Path(self.temp.name).rglob('*.json')))

    def test_row_limit(self):
        rows=[{'box':[20,39,180,50],'anchor':'','region_index':0}]*40
        with patch.object(candidate,'warning_windows',return_value=rows):
            result=candidate.read_region_rows(picture(),[{'box':[100,100,900,900]}])
        self.assertEqual(result['windows'],32);self.assertEqual(len(result['lines']),32)
        self.assertEqual(len({row['id'] for row in result['lines']}),32)

if __name__=='__main__':unittest.main()
