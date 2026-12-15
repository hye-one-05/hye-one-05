import copy,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'scripts'))
from comparison_metrics import score,basis_matches,aggregate
from eyes.baselines import run_baseline
from eyes.personalization import Profile


class ComparisonMetricTests(unittest.TestCase):
    def setUp(self):
        self.ref={'allergens':{'우유':'CONTAINS'},'sugar':{'value_g':2.4,'basis_amount':50,'basis_unit':'g'}}
        self.profile={'allergens':['우유'],'sugar_limit_g_per_100g':10}

    def test_unknown_does_not_get_positive_recall(self):
        s=score({'allergen_results':[],'speech':'우유는 확인하지 못했습니다.'},self.ref,self.profile)
        self.assertEqual(s['known_positive_recalled'],0);self.assertEqual(s['allergy_omissions'],1)

    def test_unknown_reference_does_not_credit_network_failure(self):
        r=copy.deepcopy(self.ref);r['allergens']['우유']='UNKNOWN'
        self.assertEqual(score({'error':'timeout'},r,self.profile)['decision_correct'],0)

    def test_structured_match_without_spoken_fact_is_omission(self):
        s=score({'allergen_results':[{'allergen':'우유','decision':'CONTAINS'}],'speech':'제품을 확인했습니다.'},self.ref,self.profile)
        self.assertEqual(s['decision_correct'],1);self.assertEqual(s['known_positive_recalled'],0)

    def test_precaution_cannot_be_scored_as_contains(self):
        r=copy.deepcopy(self.ref);r['allergens']['우유']='MAY_CONTAIN'
        s=score({'allergen_results':[{'allergen':'우유','decision':'CONTAINS'}],'speech':'우유 함유'},r,self.profile)
        self.assertEqual(s['unsupported_profile_claims'],1)

    def test_other_allergen_uncertainty_does_not_erase_spoken_milk(self):
        o={'allergen_results':[{'allergen':'우유','decision':'CONTAINS'}],'speech':'우유 함유이며 땅콩은 확인하지 못했습니다.'}
        self.assertEqual(score(o,self.ref,self.profile)['known_positive_recalled'],1)

    def test_sugar_value_alone_cannot_get_basis_credit(self):
        s=score({'sugar_g':2.4,'sugar_basis':'100g당','speech':'당류2.4g'},self.ref,self.profile)
        self.assertEqual(s['sugar_value_correct'],1);self.assertEqual(s['sugar_value_basis_correct'],0)

    def test_total_basis_needs_matching_quantity(self):
        self.assertFalse(basis_matches('총내용량당',self.ref['sugar']))
        self.assertTrue(basis_matches('총내용량당',self.ref['sugar'],'50g'))
        self.assertFalse(basis_matches('총내용량당',self.ref['sugar'],'500g'))

    def test_zero_does_not_equal_missing(self):
        r=copy.deepcopy(self.ref);r['sugar']['value_g']=None
        self.assertEqual(score({'sugar_g':0},r,self.profile)['sugar_value_correct'],0)

    def test_aggregate_has_null_denominator_and_all_cases(self):
        self.assertEqual(aggregate([score({'error':'timeout'},self.ref,self.profile)])['completion_rate'],0)
        p={**self.profile,'sugar_limit_g_per_100g':None}
        self.assertIsNone(aggregate([score({},self.ref,p)])['sugar_value_accuracy'])

    def test_token_cap_change_cannot_reuse_historical_baseline_cache(self):
        buf=io.BytesIO();Image.new('RGB',(200,200),'red').save(buf,'PNG')
        payload={'product_name':None,'allergen_results':[],'sugar_g':None,'sugar_basis':None,'needs_additional_image':True,'speech':'확인 불가'}
        response={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(payload)}]}}]}
        with tempfile.TemporaryDirectory() as folder,patch('eyes.baselines.LOCAL',Path(folder)),patch('eyes.baselines.request_json',return_value=response) as request:
            run_baseline(buf.getvalue(),'B0',Profile(),2048);run_baseline(buf.getvalue(),'B0',Profile(),4096)
            result=run_baseline(buf.getvalue(),'B0',Profile(),4096)
            self.assertEqual(request.call_count,2);self.assertTrue(result['cache_hit'])
            self.assertEqual(request.call_args.args[1]['generationConfig']['maxOutputTokens'],4096)


if __name__=='__main__':unittest.main()
