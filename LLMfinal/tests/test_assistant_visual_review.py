"""AI annotations must never become human gold or alter frozen predictions."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
from eyes import verification as v, verification_web as web
from rescore_assistant_visual import validate_review, uncertainty_sensitivity


class VisualReferenceTests(unittest.TestCase):
    def setUp(self):
        self.review = json.loads((ROOT / 'data/annotations/assistant_visual_service_review_v1.json').read_text(encoding='utf-8'))
        self.protocol = json.loads((ROOT / 'data/manifests/service_verification_v1.json').read_text(encoding='utf-8'))

    def test_ai_reference_is_complete_but_variant_ambiguity_is_excluded(self):
        refs = validate_review(self.review, self.protocol)
        self.assertEqual(len(refs), 10)
        self.assertFalse(refs['S005']['allergen_scoreable']['밀'])
        self.assertEqual(refs['L003']['sugar']['basis_amount'], 250)

    def test_ai_reference_cannot_be_marked_human_gold(self):
        for key, value in [('reviewer_type', 'human'), ('human_reviewed', True), ('independent_human_gold', True)]:
            with self.subTest(key=key):
                changed = copy.deepcopy(self.review); changed[key] = value
                with self.assertRaises(ValueError): validate_review(changed, self.protocol)

    def test_changed_cohort_or_image_is_rejected(self):
        changed = copy.deepcopy(self.review); changed['rows'].pop()
        with self.assertRaises(ValueError): validate_review(changed, self.protocol)
        changed = copy.deepcopy(self.review); changed['rows'][0]['image_sha256'] = 'different'
        with self.assertRaises(ValueError): validate_review(changed, self.protocol)

    def test_excluded_field_and_sugar_basis_must_be_explicit(self):
        changed = copy.deepcopy(self.review)
        next(r for r in changed['rows'] if r['id'] == 'S005')['allergen_scoreable']['밀'] = True
        with self.assertRaises(ValueError): validate_review(changed, self.protocol)
        changed = copy.deepcopy(self.review)
        next(r for r in changed['rows'] if r['id'] == 'L003')['sugar']['basis_amount'] = None
        with self.assertRaises(ValueError): validate_review(changed, self.protocol)

    def test_sensitivity_only_normalizes_audited_nonappearance_without_mutating_predictions(self):
        refs = validate_review(self.review, self.protocol)
        rows = [{'id': sid, 'method': method, 'output': {'allergen_results': [{'allergen': '우유', 'decision': state}]}}
                for sid, method, state in [('S003', 'VLM_ONLY', 'NOT_DECLARED_IN_READ_LABEL'),
                                           ('S003', 'VLM_ONLY', 'CONTAINS'),
                                           ('S003', 'EYES_DB', 'NOT_DECLARED_IN_READ_LABEL'),
                                           ('S001', 'VLM_ONLY', 'NOT_DECLARED_IN_READ_LABEL')]]
        original = copy.deepcopy(rows)
        changed, accepted = uncertainty_sensitivity(rows, refs)
        self.assertEqual(rows, original)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(changed[0]['output']['allergen_results'][0]['decision'], 'UNKNOWN')
        self.assertEqual(changed[1:], original[1:])


class ReadOnlyAISummaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.base = self.root / 'experiments/assistant_visual_review'
        (self.base / 'run').mkdir(parents=True)
        self.pointer = self.base / 'latest.json'
        self.pointer.write_text(json.dumps({'directory': 'experiments/assistant_visual_review/run'}), encoding='utf-8')
        self.result = {'reference_type': 'AI_assistant_visual_review_nonblind', 'ai_reviewed_products': 10,
                       'comparison': {'methods': {'EYES_DB': {'known_positive_recalled': 15, 'known_positive_total': 18}}},
                       'new_gemini_calls': 0}
        self.metrics = self.base / 'run/metrics.json'
        self.metrics.write_text(json.dumps(self.result), encoding='utf-8')
        self.root_patch = patch.object(v, 'ROOT', self.root); self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop(); self.temp.cleanup()

    def test_read_only_summary_does_not_write_human_gold(self):
        with patch.object(v, 'save_review', side_effect=AssertionError('No human writes')):
            result = web.ai_result()
        self.assertEqual(result['ai_reviewed_products'], 10)
        self.assertFalse(result['independent_test'])
        self.assertEqual(result['human_reviewed_products'], 0)
        self.assertFalse((self.root / '.local').exists())

    def test_missing_or_wrong_reference_type_is_not_shown(self):
        self.metrics.unlink(); self.assertEqual(web.ai_result()['ai_reviewed_products'], 0)
        self.result['reference_type'] = 'human_gold'
        self.metrics.write_text(json.dumps(self.result), encoding='utf-8')
        self.assertIsNone(web.ai_evaluation())

    def test_pointer_cannot_escape_ai_experiment_directory(self):
        self.pointer.write_text(json.dumps({'directory': 'experiments/elsewhere'}), encoding='utf-8')
        self.assertIsNone(web.ai_evaluation())

    def test_cached_reprocessing_takes_priority_without_erasing_old_evaluation(self):
        recovery=self.root/'experiments/allergen_recovery_v1';(recovery/'run').mkdir(parents=True)
        (recovery/'latest.json').write_text(json.dumps({'directory':'experiments/allergen_recovery_v1/run'}),encoding='utf-8')
        result=copy.deepcopy(self.result);result['evaluation_type']='cached_response_reprocessing'
        result['before_comparison']=copy.deepcopy(self.result['comparison'])
        result['comparison']['methods']['EYES_DB']['known_positive_recalled']=18
        (recovery/'run/metrics.json').write_text(json.dumps(result),encoding='utf-8')
        shown=web.ai_result()
        self.assertTrue(shown['cached_response_reprocessing'])
        self.assertEqual(shown['methods']['EYES_DB']['known_positive_recalled'],18)
        self.assertEqual(shown['previous_methods']['EYES_DB']['known_positive_recalled'],15)
        self.assertEqual(json.loads(self.metrics.read_text(encoding='utf-8')),self.result)

    def test_invalid_reprocessing_pointer_falls_back_to_original_ai_review(self):
        recovery=self.root/'experiments/allergen_recovery_v1';recovery.mkdir(parents=True)
        (recovery/'latest.json').write_text(json.dumps({'directory':'experiments/assistant_visual_review/run'}),encoding='utf-8')
        self.assertFalse(web.ai_result()['cached_response_reprocessing'])
        self.assertEqual(web.ai_result()['methods']['EYES_DB']['known_positive_recalled'],15)


if __name__ == '__main__': unittest.main()
