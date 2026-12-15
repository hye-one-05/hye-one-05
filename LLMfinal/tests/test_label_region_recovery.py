"""Region recovery is optional, grounded, bounded and separate from raw caches."""
import copy
import json
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from eyes import pipeline
from eyes.budget import BudgetError
from eyes.cache_policy import CacheMissError
from eyes.config import MODEL, PaidApiDisabledError
from eyes.gemini import GeminiError
from eyes.privacy import retention_scope, write_cache
from test_verification_schedule import observation, line


def row(text, y=0, *, partial=False):
    value = line()
    value.update(id=f'roi-{y}-{text}', text=text, pass_id='region_test',
                 polygon=[[10, y+10], [210, y+10], [210, y+30], [10, y+30]])
    if partial:
        value['partial_right'] = True
    return value


def fact():
    value = observation()
    value['allergen_declarations'].insert(0,
        {'allergen': '우유', 'kind': 'CONTAINS', 'evidence_text': '우유 함유'})
    value['sugar'] = {'status': 'visible', 'value_g': 3.0, 'basis': '100g당', 'evidence_text': '당류3g'}
    return {'image_id': 'region-test', 'image_meta': {'size': [400, 300], 'sha256': 'a'*64},
            'model': MODEL, 'observation': value, 'raw_response': {'original': True},
            'ocr': {'engine': 'paddle', 'lines': [row('우유 함유'), row('100g당', 60), row('당류3g', 90)],
                    'detail_lines': [], 'ingredient_rows_version': pipeline.INGREDIENT_ROWS_VERSION,
                    'allergen_rows_version': pipeline.ALLERGEN_ROWS_VERSION}}


def plan(*, multiple=False):
    return {'plan': {'multiple_products': multiple,
                     'regions': [] if multiple else [{'kind': 'allergen', 'box': [0, 0, 1000, 1000]}]},
            'version': 'test-regions', 'model': MODEL, 'cache_hit': True, 'physical_calls': 0}


def crop_result(lines=None, partial_lines=None):
    return {'engine': 'paddle/regions', 'lines': [row('땅콩 혼입가능')] if lines is None else lines,
            'partial_lines': partial_lines or [], 'regions': [], 'latency_seconds': .1, 'cache_hit': True}


class LabelRegionRecoveryTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(pipeline, 'api_generation_enabled', return_value=True))
        for name in ['read_image', 'read_allergen_rows', 'read_ingredient_rows', 'generate_observation']:
            stack.enter_context(patch.object(pipeline, name, side_effect=AssertionError('unexpected real inference')))

    def test_cache_only_forwards_false_and_cache_miss_preserves_verified_facts(self):
        with patch.object(pipeline, 'locate_regions', side_effect=CacheMissError('not stored')) as locate, \
             patch.object(pipeline, 'read_regions', side_effect=AssertionError('no cached plan')):
            result = pipeline.verify_with_detail(fact(), b'fake')
        self.assertIs(locate.call_args.kwargs['allow_generation'], False)
        locate.assert_called_once()
        self.assertIn({'allergen': '우유', 'kind': 'CONTAINS'}, result['verified']['allergens'])
        self.assertFalse(any(a['allergen'] == '땅콩' for a in result['verified']['allergens']))
        self.assertEqual(result['verified']['sugar'], {'value_g': 3.0, 'basis': '100g당'})

    def test_generation_permission_is_forwarded_and_success_is_attempted_once(self):
        value = fact()
        before = copy.deepcopy((value['observation'], value['raw_response']))
        with patch.object(pipeline, 'locate_regions', return_value=plan()) as locate, \
             patch.object(pipeline, 'read_regions', return_value=crop_result()) as reader:
            result = pipeline.verify_with_detail(value, b'fake', allow_region_generation=True)
            self.assertIn({'allergen': '땅콩', 'kind': 'MAY_CONTAIN'}, result['verified']['allergens'])
            again = pipeline.verify_with_detail(result, b'fake', allow_region_generation=True)
        locate.assert_called_once()
        self.assertIs(locate.call_args.kwargs['allow_generation'], True)
        reader.assert_called_once()
        self.assertEqual(again['verified']['allergens'], result['verified']['allergens'])
        self.assertEqual((value['observation'], value['raw_response']), before)

    def test_same_allergen_missing_kind_is_not_hidden_by_known_contains(self):
        value = fact()
        value['observation']['allergen_declarations'][-1] = {
            'allergen': '우유', 'kind': 'MAY_CONTAIN', 'evidence_text': '우유 혼입가능'}
        with patch.object(pipeline, 'locate_regions', return_value=plan()) as locate, \
             patch.object(pipeline, 'read_regions', return_value=crop_result([row('우유 혼입가능')])):
            result = pipeline.verify_with_detail(value, b'fake', allow_region_generation=True)
        locate.assert_called_once()
        self.assertEqual({(x['allergen'], x['kind']) for x in result['verified']['allergens']},
                         {('우유', 'CONTAINS'), ('우유', 'MAY_CONTAIN')})

    def test_sugar_only_omission_uses_crop_header_and_sugar_row(self):
        value = fact()
        value['observation']['allergen_declarations'] = value['observation']['allergen_declarations'][:1]
        value['observation']['sugar'].update(value_g=3.7, evidence_text='당류3.7g')
        value['ocr']['lines'] = value['ocr']['lines'][:1]
        nutrition_plan=plan();nutrition_plan['plan']['regions'][0]['kind']='nutrition'
        with patch.object(pipeline, 'locate_regions', return_value=nutrition_plan) as locate, \
             patch.object(pipeline, 'read_regions', return_value=crop_result([row('100g당'), row('당류3.7g', 40)])) as reader:
            result = pipeline.verify_with_detail(value, b'fake', allow_region_generation=True)
        locate.assert_called_once()
        self.assertEqual(reader.call_args.args[1],nutrition_plan['plan']['regions'])
        self.assertEqual(result['verified']['sugar'], {'value_g': 3.7, 'basis': '100g당'})

    def test_disabled_ocr_explicit_ambiguity_and_local_fallback_skip_region_step(self):
        for case in ['disabled', 'variant_ambiguous', 'identity_conflict', 'fallback']:
            with self.subTest(case=case):
                value = fact()
                if case == 'disabled':
                    value['ocr']['engine'] = 'disabled'
                elif case == 'fallback':
                    value['fallback_used'] = True
                    value['extraction_method'] = 'local_ocr_rules_fallback'
                else:
                    value['observation'][case] = True
                with patch.object(pipeline, 'locate_regions', side_effect=AssertionError('recovery forbidden')), \
                     patch.object(pipeline, 'read_regions', side_effect=AssertionError('recovery forbidden')):
                    pipeline.verify_with_detail(value, b'fake', allow_region_generation=True)

    def test_transient_failure_retains_prior_verified_facts_without_retry(self):
        for error in [GeminiError(503, 'unavailable', category='http'),
                      GeminiError(None, 'offline', category='network')]:
            with self.subTest(category=error.category):
                with patch.object(pipeline, 'locate_regions', side_effect=error) as locate, \
                     patch.object(pipeline, 'read_regions', side_effect=AssertionError('no plan')):
                    result = pipeline.verify_with_detail(fact(), b'fake', allow_region_generation=True)
                locate.assert_called_once()
                self.assertIn({'allergen': '우유', 'kind': 'CONTAINS'}, result['verified']['allergens'])
                self.assertEqual(result['verified']['sugar'], {'value_g': 3.0, 'basis': '100g당'})
                self.assertFalse(any(x['allergen'] == '땅콩' for x in result['verified']['allergens']))

    def test_quota_budget_and_paid_guards_propagate_without_local_bypass(self):
        for error in [GeminiError(429, 'quota', category='http'), BudgetError('daily cap'),
                      PaidApiDisabledError('Free confirmation required')]:
            with self.subTest(error=type(error).__name__):
                with patch.object(pipeline, 'locate_regions', side_effect=error) as locate, \
                     patch.object(pipeline, 'read_regions', side_effect=AssertionError('no plan')):
                    with self.assertRaises(type(error)) as caught:
                        pipeline.verify_with_detail(fact(), b'fake', allow_region_generation=True)
                self.assertIs(caught.exception, error)
                locate.assert_called_once()

    def test_multiple_products_withholds_existing_facts_without_revival(self):
        value = fact()
        before = copy.deepcopy((value['observation'], value['raw_response']))
        with patch.object(pipeline, 'locate_regions', return_value=plan(multiple=True)) as locate, \
             patch.object(pipeline, 'read_regions', side_effect=AssertionError('ambiguous products')):
            for _ in range(2):
                value = pipeline.verify_with_detail(value, b'fake', allow_region_generation=True)
                self.assertEqual(value['verified']['allergens'], [])
                self.assertEqual(value['verified']['values'], {})
                self.assertIsNone(value['verified']['sugar'])
                self.assertTrue(value['verified']['variant_ambiguous'])
                self.assertTrue(all(e['status'] == 'UNSUPPORTED' for e in value['verified']['evidence']))
        locate.assert_called_once()
        self.assertEqual((value['observation'], value['raw_response']), before)

    def test_partial_crop_lines_never_become_food_evidence(self):
        value = fact()
        value['observation']['allergen_declarations'].append(
            {'allergen': '밀', 'kind': 'CONTAINS', 'evidence_text': '밀 함유'})
        partial = row('밀 함유', 50, partial=True)
        with patch.object(pipeline, 'locate_regions', return_value=plan()), \
             patch.object(pipeline, 'read_regions', return_value=crop_result(partial_lines=[partial])):
            result = pipeline.verify_with_detail(value, b'fake', allow_region_generation=True)
        self.assertIn({'allergen': '땅콩', 'kind': 'MAY_CONTAIN'}, result['verified']['allergens'])
        self.assertFalse(any(x['allergen'] == '밀' for x in result['verified']['allergens']))
        self.assertNotIn(partial, result['ocr']['detail_lines'])
        self.assertTrue(any(x.get('pass_id') == 'region_test' for x in result['ocr']['detail_lines']))

    def test_primary_cache_is_saved_once_before_recovery_and_never_rewritten(self):
        value = fact()
        response = {'candidates': [{'finishReason': 'STOP',
                    'content': {'parts': [{'text': json.dumps(value['observation'], ensure_ascii=False)}]}}],
                    'modelVersion': 'test', 'usageMetadata': {}}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            snapshots = []

            def locate_after_primary_save(*args, **kwargs):
                files = list((root/'cache/extractions').glob('*.json'))
                self.assertEqual(len(files), 1)
                saved = json.loads(files[0].read_text(encoding='utf-8'))
                self.assertEqual(saved['raw_response'], response)
                self.assertNotIn('region_recovery', saved)
                self.assertEqual(saved['ocr']['detail_lines'], [])
                snapshots.append(files[0].read_bytes())
                return plan()

            with patch.object(pipeline, 'LOCAL', root), \
                 patch.object(pipeline, 'prepare_image', return_value=(b'prepared', value['image_meta'])), \
                 patch.object(pipeline, 'read_image', return_value=copy.deepcopy(value['ocr'])), \
                 patch.object(pipeline, 'generate_observation', return_value=response) as generate, \
                 patch.object(pipeline, 'locate_regions', side_effect=locate_after_primary_save) as locate, \
                 patch.object(pipeline, 'read_regions', return_value=crop_result()), \
                 patch.object(pipeline, 'write_cache', wraps=write_cache) as writer:
                first = pipeline.extract_image(b'fake')
                second = pipeline.extract_image(b'fake', allow_generation=False)
            self.assertEqual(writer.call_count, 1)
            generate.assert_called_once()
            self.assertEqual([c.kwargs['allow_generation'] for c in locate.call_args_list], [True, False])
            self.assertEqual(snapshots[0], snapshots[1])
            for result in [first, second]:
                self.assertIn({'allergen': '땅콩', 'kind': 'MAY_CONTAIN'}, result['verified']['allergens'])

    def test_guest_recovery_does_not_persist_primary_extraction(self):
        value = fact()
        response = {'candidates': [{'finishReason': 'STOP',
                    'content': {'parts': [{'text': json.dumps(value['observation'], ensure_ascii=False)}]}}]}
        with tempfile.TemporaryDirectory() as folder, retention_scope(False):
            root = Path(folder)
            with patch.object(pipeline, 'LOCAL', root), \
                 patch.object(pipeline, 'prepare_image', return_value=(b'prepared', value['image_meta'])), \
                 patch.object(pipeline, 'read_image', return_value=copy.deepcopy(value['ocr'])), \
                 patch.object(pipeline, 'generate_observation', return_value=response), \
                 patch.object(pipeline, 'locate_regions', return_value=plan()), \
                 patch.object(pipeline, 'read_regions', return_value=crop_result()):
                result = pipeline.extract_image(b'fake')
            self.assertIn({'allergen': '땅콩', 'kind': 'MAY_CONTAIN'}, result['verified']['allergens'])
            self.assertEqual(list(root.rglob('*.json')), [])


if __name__ == '__main__':
    unittest.main()
