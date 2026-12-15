import io
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw
from eyes import ocr
from eyes.privacy import retention_scope


def sample():
    image = Image.new('RGB', (200, 150), 'white')
    ImageDraw.Draw(image).rectangle((30, 30, 130, 90), fill='black')
    stream = io.BytesIO()
    image.save(stream, format='PNG')
    return stream.getvalue()


class OCRSingleFlightTests(unittest.TestCase):
    def test_guests_share_inflight_result_without_saving_their_text(self):
        def predict(_):
            time.sleep(.04)
            return [{'rec_texts': ['시험상품'], 'rec_scores': [.99], 'rec_polys': [[[10, 10], [90, 10], [90, 30], [10, 30]]]}]
        def read_guest(_):
            with retention_scope(False):
                return ocr.read_image(sample())
        engine = Mock()
        engine.predict.side_effect = predict
        with tempfile.TemporaryDirectory() as folder, patch.object(ocr, 'LOCAL', Path(folder)), patch.object(ocr, '_load_engine', return_value=engine):
            with ThreadPoolExecutor(max_workers=3) as pool:
                outputs = list(pool.map(read_guest, range(3)))
            self.assertEqual(engine.predict.call_count, 1)
            self.assertEqual(sum(bool(x.get('shared_request')) for x in outputs), 2)
            self.assertEqual(list(Path(folder).rglob('*.json')), [])
            self.assertEqual(ocr._pending, {})

    def test_concurrent_identical_uploads_only_infer_once(self):
        def predict(_):
            time.sleep(.04)
            return [{'rec_texts': ['시험상품'], 'rec_scores': [.99], 'rec_polys': [[[10, 10], [90, 10], [90, 30], [10, 30]]]}]
        engine = Mock()
        engine.predict.side_effect = predict
        with tempfile.TemporaryDirectory() as folder, patch.object(ocr, 'LOCAL', Path(folder)), patch.object(ocr, '_load_engine', return_value=engine):
            with ThreadPoolExecutor(max_workers=3) as pool:
                outputs = list(pool.map(lambda _: ocr.read_image(sample()), range(3)))
            self.assertEqual(engine.predict.call_count, 1)
            self.assertEqual(sum(x['cache_hit'] for x in outputs), 2)
            self.assertTrue(all(x['lines'][0]['text'] == '시험상품' for x in outputs))
            self.assertEqual(ocr._pending, {})

    def test_cache_bypass_still_means_separate_inference(self):
        engine = Mock()
        engine.predict.return_value = [{'rec_texts': [], 'rec_scores': [], 'rec_polys': []}]
        with tempfile.TemporaryDirectory() as folder, patch.object(ocr, 'LOCAL', Path(folder)), patch.object(ocr, '_load_engine', return_value=engine):
            ocr.read_image(sample(), cache=False)
            ocr.read_image(sample(), cache=False)
            self.assertEqual(engine.predict.call_count, 2)
            self.assertFalse((Path(folder) / 'cache/ocr').exists())

    def test_failed_inference_does_not_leave_a_stuck_lock(self):
        engine = Mock()
        engine.predict.side_effect = [RuntimeError('failed'), [{'rec_texts': [], 'rec_scores': [], 'rec_polys': []}]]
        with tempfile.TemporaryDirectory() as folder, patch.object(ocr, 'LOCAL', Path(folder)), patch.object(ocr, '_load_engine', return_value=engine):
            with self.assertRaises(RuntimeError):
                ocr.read_image(sample())
            self.assertEqual(ocr._pending, {})
            self.assertEqual(ocr.read_image(sample())['lines'], [])


if __name__ == '__main__':
    unittest.main()
