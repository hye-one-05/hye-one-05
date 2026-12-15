import json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'scripts'))
from rescore_adjudicated import scoped_score


class AdjudicatedReferenceTests(unittest.TestCase):
    def setUp(self):
        r=json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))
        self.reference=r;self.rows={x['id']:x for x in r['rows']}

    def test_nonblind_review_is_never_human_gold(self):
        self.assertFalse(self.reference['independent_human_gold']);self.assertTrue(self.reference['new_benchmark_outputs_seen'])

    def test_masked_unknown_is_not_an_extra_correct_answer(self):
        ref=self.rows['L006']['views']['full']
        s=scoped_score({'allergen_results':[],'speech':'미확인'},ref,{'allergens':['우유'],'sugar_limit_g_per_100g':None})
        self.assertEqual(s['decision_total'],0);self.assertEqual(s['decision_correct'],0)

    def test_partial_ingredients_cannot_be_erased_with_the_stripe(self):
        r=self.rows['L007']['views']['partial']
        self.assertEqual(r['allergens']['땅콩'],'CONTAINS');self.assertEqual(r['allergens']['우유'],'CONTAINS')
        self.assertFalse(r['allergen_scoreable']['밀'])

    def test_comparison_marketing_is_excluded_not_called_false(self):
        r=self.rows['L004']['views']['partial']
        s=scoped_score({'sugar_g':2.4,'sugar_basis':'50g당'},r,{'allergens':['밀'],'sugar_limit_g_per_100g':10})
        self.assertEqual(s['sugar_cases'],0);self.assertEqual(s['sugar_unsupported_claims'],0)


if __name__=='__main__':unittest.main()
