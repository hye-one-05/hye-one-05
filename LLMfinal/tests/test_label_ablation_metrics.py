import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
from label_ablation_metrics import aggregate, score


class AblationMetricsTests(unittest.TestCase):
    profile = {'allergens': ['우유'], 'sugar_limit_g_per_100g': None}

    def reference(self, state):
        return {'allergens': {'우유': state}, 'sugar': {'value_g': None},
                'allergen_scoreable': {'우유': True}}

    def output(self, state):
        return {'allergen_results': [{'allergen': '우유', 'decision': state}], 'speech': '현재 읽은 표시에서 우유를 확인하지 못했습니다.'}

    def test_scoped_nonappearance_is_not_an_unsupported_positive(self):
        result = score(self.output('NOT_DECLARED_IN_READ_LABEL'), self.reference('UNKNOWN'), self.profile)
        self.assertEqual(result['decision_correct'], 0)
        self.assertEqual(result['scoped_nonappearance_vs_unknown'], 1)
        self.assertEqual(result['unsupported_positive_decisions'], 0)

    def test_unsupported_contains_and_wrong_precaution_are_separate(self):
        result = score(self.output('CONTAINS'), self.reference('MAY_CONTAIN'), self.profile)
        self.assertEqual(result['unsupported_positive_decisions'], 1)
        self.assertEqual(result['scoped_nonappearance_vs_unknown'], 0)

    def test_known_positive_missed_is_not_credited_for_abstention(self):
        result = score(self.output('UNKNOWN'), self.reference('CONTAINS'), self.profile)
        self.assertEqual(result['known_positive_abstentions'], 1)
        self.assertEqual(result['known_positive_recalled'], 0)

    def test_failed_request_does_not_get_unknown_correctness(self):
        result = score({'error': 'Timeout'}, self.reference('UNKNOWN'), self.profile)
        self.assertEqual(result['appropriate_unknown_decisions'], 0)
        self.assertEqual(result['completed'], 0)

    def test_unscorable_field_and_aggregate_do_not_invent_denominators(self):
        reference = self.reference('UNKNOWN')
        reference['allergen_scoreable']['우유'] = False
        result = aggregate([score(self.output('CONTAINS'), reference, self.profile)])
        self.assertEqual(result['decision_total'], 0)
        self.assertEqual(result['unsupported_positive_decisions'], 0)
        self.assertIsNone(result['decision_accuracy'])


if __name__ == '__main__':
    unittest.main()
