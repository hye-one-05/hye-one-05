"""Only same-photo independently verified OCR facts can fill model omissions."""
import copy
import unittest
from unittest.mock import patch
from test_label_evidence import observation,row
from eyes.evidence import verify_with_rule_support
from eyes.personalization import Profile,describe
from eyes.pipeline import verify_with_detail


class VerifiedRuleSupplementTests(unittest.TestCase):
    def test_missing_model_fact_recovers_with_unchanged_observation_and_ocr(self):
        model=observation();ocr={'lines':[row('우유, 밀 함유',0,0)]}
        before=copy.deepcopy((model,ocr));result=verify_with_rule_support(model,ocr,'same-photo')
        self.assertEqual({x['allergen'] for x in result['allergens']},{'우유','밀'})
        self.assertEqual((model,ocr),before)
        self.assertEqual(result['rule_support']['allergens'],['우유','밀'])
        self.assertTrue(all(x.get('extraction_source')=='ocr_rules_supplement' and x['image_id']=='same-photo'
                            for x in result['evidence'] if x['status']=='OCR_SUPPORTED'))

    def test_precaution_does_not_become_contains_when_model_proposes_wrong_kind(self):
        model=observation();model['allergen_declarations']=[{'allergen':'땅콩','kind':'CONTAINS','evidence_text':'땅콩 함유'}]
        result=verify_with_rule_support(model,{'lines':[row('땅콩 혼입가능',0,0)]},'same-photo')
        self.assertEqual([(x['allergen'],x['kind']) for x in result['allergens']],[('땅콩','MAY_CONTAIN')])

    def test_empty_and_negative_ocr_remain_unknown(self):
        for lines in [[],[row('우유 함유하지 않음',0,0)],[row('알레르기 성분',0,0),row('우유가 없습니다',0,40)]]:
            verified=verify_with_rule_support(observation(),{'lines':lines},'same-photo')
            output=describe([verified],Profile(allergens=['우유']))
            self.assertEqual(output['allergen_results'][0]['decision'],'UNKNOWN')
            self.assertEqual(verified['allergens'],[])

    def test_raw_or_rule_multi_product_warning_blocks_supplements(self):
        model=observation();model['variant_ambiguous']=True
        result=verify_with_rule_support(model,{'lines':[row('우유 함유',0,0)]},'same-photo')
        self.assertEqual(result['allergens'],[])
        self.assertEqual(result['rule_support']['blocked_reason'],'variant_ambiguous')
        result=verify_with_rule_support(observation(),{'lines':[row('제품명: 초코과자',0,0),row('제품명: 딸기과자',0,40),row('우유 함유',0,80)]},'same-photo')
        self.assertEqual(result['allergens'],[])
        self.assertEqual(result['rule_support']['blocked_reason'],'identity_conflict')

    def test_supported_name_or_quantity_disagreement_blocks_supplements(self):
        model=observation();model['product_name']={'status':'visible','value':'시험','evidence_text':'제품명: 시험제로'}
        result=verify_with_rule_support(model,{'lines':[row('제품명: 시험제로',0,0),row('우유 함유',0,40)]},'same-photo')
        self.assertEqual(result['allergens'],[])
        self.assertEqual(result['rule_support']['blocked_reason'],'product_name_conflict')
        model=observation();model['net_quantity']={'status':'visible','value':'25g','evidence_text':'내용량50g(1회25g)'}
        result=verify_with_rule_support(model,{'lines':[row('내용량50g(1회25g)',0,0),row('우유 함유',0,40)]},'same-photo')
        self.assertEqual(result['allergens'],[])
        self.assertEqual(result['rule_support']['blocked_reason'],'net_quantity_conflict')

    def test_existing_verified_fact_is_not_replaced_or_duplicated(self):
        model=observation();model['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유 함유'}]
        result=verify_with_rule_support(model,{'lines':[row('우유 함유',0,0)]},'same-photo')
        self.assertEqual(result['allergens'],[{'allergen':'우유','kind':'CONTAINS'}])
        self.assertEqual(result['rule_support']['allergens'],[])
        self.assertFalse(any(x.get('extraction_source') for x in result['evidence']))

    def test_verified_contains_is_preserved_beside_model_precaution(self):
        model=observation();model['allergen_declarations']=[{'allergen':'우유','kind':'MAY_CONTAIN','evidence_text':'우유 혼입가능'}]
        before=copy.deepcopy(model)
        result=verify_with_rule_support(model,{'lines':[row('우유 함유',0,0),row('우유 혼입가능',0,60)]},'same-photo')
        self.assertEqual({(x['allergen'],x['kind']) for x in result['allergens']},
                         {('우유','CONTAINS'),('우유','MAY_CONTAIN')})
        self.assertEqual(result['rule_support']['allergens'],['우유'])
        added=[x for x in result['evidence'] if x.get('extraction_source')=='ocr_rules_supplement']
        self.assertTrue(added)
        self.assertTrue(all(x['kind']=='CONTAINS' and x['value']=='우유' for x in added))
        self.assertEqual(describe([result],Profile(allergens=['우유']))['allergen_results'][0]['decision'],'CONTAINS')
        self.assertEqual(model,before)

    def test_rule_precaution_does_not_replace_existing_contains(self):
        model=observation();model['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유 함유'}]
        result=verify_with_rule_support(model,{'lines':[row('우유 함유',0,0),row('우유 혼입가능',0,60)]},'same-photo')
        self.assertEqual(result['rule_support']['allergens'],['우유'])
        added=[x for x in result['evidence'] if x.get('extraction_source')=='ocr_rules_supplement']
        self.assertTrue(added)
        self.assertTrue(all(x['kind']=='MAY_CONTAIN' for x in added))
        self.assertEqual(describe([result],Profile(allergens=['우유']))['allergen_results'][0]['decision'],'CONTAINS')

    def test_verified_sugar_and_same_photo_total_quantity_recover(self):
        lines=[row('제품명: 시험과자',0,0),row('총내용량50g',0,40),row('총내용량당',0,80),row('당류2.4g',0,120)]
        result=verify_with_rule_support(observation(),{'lines':lines},'same-photo')
        self.assertEqual(result['sugar'],{'value_g':2.4,'basis':'총내용량당'})
        self.assertEqual(result['values']['net_quantity'],'50g')
        self.assertTrue(result['rule_support']['quantity_for_sugar'])
        output=describe([result],Profile(sugar_limit_g_per_100g=5))
        self.assertEqual(output['sugar_comparison']['value_g_per_100g'],4.8)

    def test_verified_rule_sugar_prevents_unnecessary_detail_ocr(self):
        model=observation();model['sugar']={'status':'visible','value_g':3,'basis':'50g당','evidence_text':'당류3g'}
        fact={'image_id':'same-photo','observation':model,'ocr':{'engine':'synthetic','lines':[row('50g당',0,0),row('당류2g',0,40)]}}
        with patch('eyes.pipeline.read_image',side_effect=AssertionError('already verified')):
            result=verify_with_detail(fact,b'not-read')
        self.assertEqual(result['verified']['sugar']['value_g'],2)


if __name__=='__main__':unittest.main()
