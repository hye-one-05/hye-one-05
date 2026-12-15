import io
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from pydantic import ValidationError

from eyes import label_regions as regions
from eyes.cache_policy import CacheMissError
from eyes.config import PaidApiDisabledError
from eyes.privacy import retention_scope
from eyes.personalization import Profile, describe


def image():
    buffer = io.BytesIO()
    Image.new('RGB', (400, 600), 'white').save(buffer, 'JPEG')
    return buffer.getvalue()


def response(plan):
    return {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(plan)}]}}]}


PLAN = {'multiple_products': False, 'regions': [{'kind': 'allergen', 'box': [20, 500, 700, 900]}]}


class LabelRegionTests(unittest.TestCase):
    def test_invalid_bounds_and_food_fields_are_rejected(self):
        for box in [[900, 10, 100, 200], [-1, 0, 200, 200], [0, 0, 1001, 200],
                    [0, 0, float('nan'), 200], [1, 1, 2, 2]]:
            with self.subTest(box=box), self.assertRaises(ValidationError):
                regions.RegionPlan.model_validate({'multiple_products': False, 'regions': [{'kind': 'allergen', 'box': box}]})
        with self.assertRaises(ValidationError):
            regions.RegionPlan.model_validate({**PLAN, 'allergens': ['우유']})
        with self.assertRaises(ValidationError):
            regions.RegionPlan.model_validate({**PLAN, 'multiple_products': True})

    def test_counterfactual_request_only_removes_image(self):
        ocr = {'lines': [{'text': '당류 2g', 'confidence': .99, 'polygon': [[20, 30], [100, 30], [100, 50], [20, 50]]}]}
        body = regions.region_request(image(), ocr)
        hint = json.loads(body['contents'][0]['parts'][0]['text'])
        self.assertEqual(hint['ocr'][0]['box'], [50, 50, 250, 83])
        self.assertEqual(hint['ocr'][0]['text'], '당류 2g')
        self.assertNotIn('profile', hint)
        self.assertEqual(len(body['contents'][0]['parts']), 2)

    def test_cache_and_guest_policy_preserve_original_plan(self):
        for persistent in [True, False]:
            with self.subTest(persistent=persistent), tempfile.TemporaryDirectory() as folder, \
                 patch.object(regions, 'LOCAL', Path(folder)), \
                 patch.object(regions, 'api_generation_enabled', return_value=True), \
                 patch.object(regions.gemini, 'request_json', return_value=response(PLAN)) as request:
                with retention_scope(persistent):
                    result = regions.locate_regions(image(), {'lines': []}, allow_generation=True)
                self.assertEqual(result['physical_calls'], 1)
                self.assertEqual(request.call_args.kwargs['timeout'], regions.TIMEOUT_SECONDS)
                self.assertEqual(bool(list(Path(folder).rglob('*.json'))), persistent)
                if persistent:
                    again = regions.locate_regions(image(), {'lines': []}, allow_generation=False)
                    self.assertEqual(request.call_count, 1)
                    self.assertTrue(again['cache_hit'])
                    self.assertEqual(again['plan'], result['plan'])
                    # A changed OCR context must not reuse a stale region plan.
                    with self.assertRaises(CacheMissError):
                        regions.locate_regions(image(), {'lines': [{'text': '달라진 원문', 'confidence': .9, 'polygon': [[1,1],[20,1],[20,20],[1,20]]}]})

    def test_disabled_mode_and_cache_only_never_send_request(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(regions, 'LOCAL', Path(folder)), \
             patch.object(regions, 'api_generation_enabled', return_value=False), patch.object(regions.gemini, 'request_json') as request:
            with self.assertRaises(CacheMissError):
                regions.locate_regions(image(), {'lines': []})
            with self.assertRaises(PaidApiDisabledError):
                regions.locate_regions(image(), {'lines': []}, allow_generation=True)
            request.assert_not_called()

    def test_local_heading_control_is_bounded_without_reference_input(self):
        plan = regions.local_regions({'lines': []}, [400, 600])
        self.assertEqual(len(plan), 2)
        self.assertEqual({x['kind'] for x in plan}, {'allergen', 'nutrition'})
        for row in plan:
            self.assertEqual(len(row['box']), 4)
            self.assertTrue(all(0 <= x <= 1000 for x in row['box']))

    def test_multiple_product_warning_withholds_existing_positive_facts(self):
        original={'values':{'product_name':'상품','ingredients':'우유','net_quantity':'100g'},
                  'allergens':[{'allergen':'우유','kind':'CONTAINS'}],
                  'sugar':{'value_g':8,'basis':'100g당'},'evidence':[{'status':'OCR_SUPPORTED','field':'allergen','value':'우유'}]}
        before=copy.deepcopy(original)
        held=regions.withhold_multiple_products(original)
        output=describe([held],Profile(allergens=['우유'],sugar_limit_g_per_100g=5))
        self.assertEqual(original,before)
        self.assertEqual(output['allergen_results'][0]['decision'],'UNKNOWN')
        self.assertIsNone(output['sugar'])
        self.assertIsNone(output['product_name'])
        self.assertTrue(output['needs_additional_image'])
        self.assertTrue(all(x['status']=='UNSUPPORTED' for x in output['evidence']))


if __name__ == '__main__':
    unittest.main()
