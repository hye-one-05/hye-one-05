import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from eyes import pipeline
from eyes.config import MODEL, ROOT
from eyes.imaging import prepare_image
from eyes.ocr import OCR_VERSION
from eyes.schemas import ProductObservation


class CachedObservationUpgradeTests(unittest.TestCase):
    def test_common_parser_updates_old_grouped_observation_only_in_memory(self):
        stream = io.BytesIO()
        Image.new('RGB', (100, 100), 'yellow').save(stream, format='PNG')
        data = stream.getvalue()
        prepared, meta = prepare_image(data)
        absent = {'status': 'not_visible', 'value': None, 'evidence_text': None}
        observation = {'product_name': absent.copy(), 'net_quantity': absent.copy(), 'ingredients': absent.copy(),
                       'allergen_label_status': 'readable', 'allergen_declarations': [
                           {'allergen': '우유, 밀', 'kind': 'CONTAINS', 'evidence_text': '우유, 밀 함유'}],
                       'sugar': {'status': 'not_visible', 'value_g': None, 'basis': None, 'evidence_text': None},
                       'needs_additional_image': True, 'requested_region': '원재료 표시'}
        line = {'id': 'L001', 'text': '우유, 밀 함유', 'confidence': .99,
                'polygon': [[10, 10], [200, 10], [200, 30], [10, 30]]}
        value = {'image_id': meta['sha256'][:16], 'image_meta': meta, 'model': MODEL,
                 'observation': observation, 'ocr': {'engine': 'paddle', 'lines': [line]},
                 'parsing_version': 'legacy', 'parsing_notes': [], 'raw_response': {'unchanged': True},
                 'latency_seconds': 0}
        fingerprint = json.dumps({'model': MODEL, 'prompt': (ROOT / 'prompts/extract_product_v2.txt').read_text(encoding='utf-8'),
                                  'schema': ProductObservation.model_json_schema(), 'ocr': OCR_VERSION}, sort_keys=True).encode()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cache/extractions' / (hashlib.sha256(prepared + fingerprint).hexdigest() + '.json')
            path.parent.mkdir(parents=True)
            original = json.dumps(value, ensure_ascii=False).encode()
            path.write_bytes(original)
            with patch.object(pipeline, 'LOCAL', Path(folder)), \
                 patch.object(pipeline, 'generate_observation', side_effect=AssertionError('no model')), \
                 patch.object(pipeline, 'read_image', side_effect=AssertionError('no OCR')):
                output = pipeline.extract_image(data, allow_generation=False)
            self.assertEqual({x['allergen'] for x in output['verified']['allergens']}, {'우유', '밀'})
            self.assertTrue(output['observation_reprocessed'])
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(output['raw_response'], {'unchanged': True})


if __name__ == '__main__':
    unittest.main()
