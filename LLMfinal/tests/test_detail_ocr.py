import copy
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image,ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.ocr import read_image
from eyes.pipeline import verify_with_detail
from test_label_evidence import observation, row


class DetailOcrTests(unittest.TestCase):
    def test_tiles_project_to_input_coordinates_and_cache_separately(self):
        # This test exercises text-tile geometry. A truly blank picture now
        # correctly bypasses OCR, so give the fixture visible text to scan.
        image=Image.new('RGB',(800,600),'white')
        ImageDraw.Draw(image).text((30,30),'OCR coordinate fixture',fill='black')
        buffer=io.BytesIO();image.save(buffer,'PNG');data=buffer.getvalue()
        engine=Mock()
        engine.predict.return_value=[{'rec_texts':['당류 1g'],'rec_scores':[.99],
                                     'rec_polys':[[[100,40],[300,40],[300,80],[100,80]]]}]
        with tempfile.TemporaryDirectory() as folder, patch('eyes.ocr.LOCAL',Path(folder)), patch('eyes.ocr._load_engine',return_value=engine):
            detail=read_image(data,detailed=True)
            self.assertEqual(engine.predict.call_count,4)
            by_pass={r['pass_id']:r for r in detail['lines']}
            self.assertEqual(by_pass['detail_0']['polygon'],[[50,20],[150,20],[150,40],[50,40]])
            self.assertEqual(by_pass['detail_3']['polygon'],[[370,260],[470,260],[470,280],[370,280]])
            self.assertEqual(detail['coordinate_space'],'normalized_input_pixels')
            self.assertTrue(read_image(data,detailed=True)['cache_hit'])
            self.assertEqual(engine.predict.call_count,4)
            self.assertFalse(read_image(data)['cache_hit'])
            self.assertEqual(engine.predict.call_count,5)

    def test_unsupported_claim_gets_one_local_pass_then_reuses_it(self):
        o=observation();o['sugar']={'status':'visible','value_g':1,'basis':'100g당','evidence_text':'당류 1g'}
        result={'observation':o,'ocr':{'engine':'paddle','lines':[]},'image_id':'x'}
        detail={'lines':[row('100g당',0,0),row('당류 1g',0,50)],'engine':'detail','latency_seconds':1}
        with patch('eyes.pipeline.read_image',return_value=detail) as reader:
            result=verify_with_detail(result,b'actual bytes')
            self.assertEqual(result['verified']['sugar']['value_g'],1)
            verify_with_detail(result,b'actual bytes')
            reader.assert_called_once_with(b'actual bytes',detailed=True)

    def test_no_ocr_mode_does_not_silently_enable_ocr(self):
        o=observation();o['sugar']={'status':'visible','value_g':1,'basis':'100g당','evidence_text':'당류 1g'}
        result={'observation':o,'ocr':{'engine':'disabled','lines':[]},'image_id':'x'}
        with patch('eyes.pipeline.read_image',side_effect=AssertionError('disabled')):
            self.assertIsNone(verify_with_detail(result,b'bytes')['verified']['sugar'])


if __name__=='__main__':unittest.main()
