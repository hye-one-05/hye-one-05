import copy
import unittest
from test_label_evidence import observation,row
from eyes.evidence import check_observation
from eyes.personalization import Profile,describe
from eyes.personalization import same_product
from eyes.pipeline import verify_with_detail
from unittest.mock import patch
from eyes.schemas import IngredientMention


def mention(text,source='ingredient_table',quote=None,percent=None):
    return {'ingredient_text':text,'source_kind':source,'evidence_text':quote or text,'percent':percent}


def check(text,mentions=None,model_text=None,heading='원재료명',confidence=.99):
    o=observation();o['ingredient_mentions']=mentions or []
    if model_text is not None:o['ingredients']={'status':'visible','value':model_text,'evidence_text':model_text}
    line=row(text,0,40);line['confidence']=confidence
    return check_observation(o,{'lines':[row(heading,0,0,80),line]},'synthetic-development')


class IngredientSupportTests(unittest.TestCase):
    def test_literal_compounds_and_dairy_are_supported(self):
        for ingredient,allergen in [('땅콩버터','땅콩'),('볶음땅콩분태','땅콩'),('탈지분유','우유'),('전지분유','우유'),('유크림','우유'),('분리대두단백','대두'),('밀가루','밀')]:
            with self.subTest(ingredient=ingredient):
                r=check(ingredient,model_text=ingredient)
                self.assertEqual(r['allergens'][0]['allergen'],allergen)
                self.assertEqual(r['evidence'][-1]['quote'],ingredient)

    def test_local_fragment_does_not_certify_whole_ingredients(self):
        r=check('탈지분유',model_text='설탕, 탈지분유, 다른 원재료')
        self.assertIsNone(r['values']['ingredients'])
        self.assertEqual(r['allergens'][0]['allergen'],'우유')

    def test_positive_decimal_ratio_without_contains_word(self):
        r=check('호두17.5%, 귀리82.5%',[mention('호두','composition_statement','호두17.5%',17.5)],heading='원재료 구성')
        self.assertEqual(r['allergens'][0]['percent'],17.5)

    def test_ratio_needs_model_and_ocr_numeric_agreement(self):
        for quote,value in [('호두17.5%',18),('호두18%',17.5),('아몬드17.5%',17.5)]:
            self.assertEqual(check('호두17.5%',[mention('호두','composition_statement',quote,value)],heading='원료 설계')['allergens'],[])

    def test_zero_and_malformed_percentage_abstain(self):
        for text,value in [('호두0%',0),('호두1,5%',1.5),('호두1..5%',1.5),('호두125%',125)]:
            self.assertEqual(check(text,[mention('호두','composition_statement',text,value)],heading='원료구성')['allergens'],[])

    def test_zero_percentage_cannot_bypass_through_legacy_ingredient_text(self):
        for text in ['호두0%','호두1,5%','호두125%']:
            self.assertEqual(check(text,model_text=text)['allergens'],[])

    def test_composition_header_does_not_certify_an_ingredient_table(self):
        self.assertEqual(check('호두17.5%',model_text='호두17.5%',heading='원재료구성')['allergens'],[])

    def test_explicit_zero_cannot_be_a_formal_contains_claim(self):
        o=observation();o['allergen_declarations']=[{'allergen':'땅콩','kind':'CONTAINS','evidence_text':'땅콩0%함유'}]
        self.assertEqual(check_observation(o,{'lines':[row('땅콩0%함유',0,0)]},'test')['allergens'],[])

    def test_negative_comparison_precaution_are_not_contains(self):
        for text in ['호두17.5% 감소','기존 제품 호두17.5%','호두17.5% 미함유','호두17.5% 혼입가능','호두17.5% 대신 귀리','권장량 호두17.5%']:
            self.assertEqual(check(text,[mention('호두','composition_statement',text,17.5)],heading='원료구성')['allergens'],[])

    def test_missing_ingredient_header_never_uses_name_or_marketing(self):
        for heading in ['제품명','영양성분','알레르기 주의','원재료 없음']:
            self.assertEqual(check('땅콩버터',[mention('땅콩버터')],heading=heading)['allergens'],[])

    def test_low_confidence_and_requested_term_typo_abstain(self):
        self.assertEqual(check('탈지분유',[mention('탈지분유')],confidence=.84)['allergens'],[])
        self.assertEqual(check('탈지분우',[mention('탈지분유')])['allergens'],[])

    def test_cocoa_butter_plant_cream_buckwheat_do_not_become_milk_wheat(self):
        r=check('코코아버터, 식물성크림, 메밀가루',model_text='코코아버터, 식물성크림, 메밀가루')
        self.assertFalse(any(x['allergen'] in ['우유','밀'] for x in r['allergens']))

    def test_ocr_only_and_model_only_are_not_enough(self):
        self.assertEqual(check('탈지분유')['allergens'],[])
        self.assertEqual(check('설탕',[mention('탈지분유')])['allergens'],[])

    def test_wrapped_token_support_keeps_source_rows_and_not_other_passes(self):
        o=observation();o['ingredient_mentions']=[mention('탈지분유')]
        original=[row('원재료명',0,0,100),row('탈지',0,40),row('분유',0,71)]
        r=check_observation(o,{'lines':original},'test')
        self.assertEqual(r['allergens'][0]['allergen'],'우유')
        e=next(e for e in r['evidence'] if e.get('support_method')=='ingredient_table_component')
        self.assertEqual([line['text'] for line in e['lines']],['탈지','분유'])
        different_pass=[*original[:2],{**original[2],'pass_id':'detail_0'}]
        self.assertEqual(check_observation(o,{'lines':different_pass},'test')['allergens'],[])

    def test_negative_row_remains_a_barrier_to_wrapped_tokens(self):
        o=observation();o['ingredient_mentions']=[mention('탈지분유')]
        lines=[row('원재료명',0,0,100),row('탈지',0,40),row('미사용',0,71),row('분유',0,102)]
        self.assertEqual(check_observation(o,{'lines':lines},'test')['allergens'],[])

    def test_formal_contains_closes_ingredients_before_split_precaution(self):
        o=observation();o['ingredient_mentions']=[mention('땅콩')]
        o['allergen_declarations']=[{'allergen':'땅콩','kind':'MAY_CONTAIN','evidence_text':'땅콩, 밀 혼입가능'}]
        lines=[row('원재료명',0,0,100),row('쌀, 설탕',0,40),row('우유 함유',0,80),
               row('땅콩, 밀',0,120),row('혼입가능',0,151)]
        r=check_observation(o,{'lines':lines},'test')
        self.assertEqual(r['allergens'],[{'allergen':'땅콩','kind':'MAY_CONTAIN'}])

    def test_marketing_contains_sentence_does_not_end_real_ingredient_section(self):
        o=observation();o['ingredient_mentions']=[mention('탈지분유')]
        lines=[row('원재료명',0,0,100),row('단백질 함유량에 대한 설명',0,40),row('탈지분유',0,80)]
        self.assertEqual(check_observation(o,{'lines':lines},'test')['allergens'][0]['allergen'],'우유')

    def test_split_composition_percentage_keeps_literal_source(self):
        o=observation();o['ingredient_mentions']=[mention('탈지분유','composition_statement','탈지분유17.5%',17.5)]
        lines=[row('원료구성',0,0,100),row('탈지분유',0,40),row('17.5%',0,71)]
        r=check_observation(o,{'lines':lines},'test')
        self.assertEqual(r['allergens'][0]['percent'],17.5)
        self.assertEqual(len(r['evidence'][0]['lines']),2)
        lines[2]['text']='0%'
        self.assertEqual(check_observation(o,{'lines':lines},'test')['allergens'],[])

    def test_other_column_and_after_nutrition_are_not_ingredients(self):
        o=observation();o['ingredient_mentions']=[mention('탈지분유')]
        for lines in [[row('원재료명',0,0,80),row('탈지분유',1200,40,200)],
                      [row('원재료명',0,0,80),row('영양정보',0,60,500),row('탈지분유',0,100)]]:
            self.assertEqual(check_observation(o,{'lines':lines},'test')['allergens'],[])

    def test_short_contains_footer_closes_wide_ingredient_column(self):
        o=observation();o['ingredient_mentions']=[mention(a) for a in ['밀','우유','땅콩']]
        o['allergen_declarations']=[{'allergen':'대두','kind':'CONTAINS','evidence_text':'대두 함유'}]
        lines=[row('원재료명',0,0,80),row('귀리, 설탕',0,40,600),row('대두 함유',0,80,90),
               row('·밀, 우유, 땅콩, 호두',0,120,600),row('혼입가능',0,160,600)]
        verified=check_observation(o,{'lines':lines},'synthetic-development')
        self.assertEqual(verified['allergens'],[{'allergen':'대두','kind':'CONTAINS'}])

    def test_short_footer_in_another_column_does_not_block_valid_ingredient(self):
        o=observation();o['ingredient_mentions']=[mention('탈지분유')]
        lines=[row('원재료명',700,0,80),row('대두 함유',0,40,90),row('탈지분유',700,80,400)]
        verified=check_observation(o,{'lines':lines},'synthetic-development')
        self.assertTrue(any(a['allergen']=='우유' and a['kind']=='CONTAINS' for a in verified['allergens']))

    def test_same_region_ratio_disagreement_is_not_supported(self):
        o=observation();o['ingredient_mentions']=[mention('호두','composition_statement','호두17.5%',17.5)]
        lines=[row('원료구성',0,0),row('호두17.5%',0,40)]
        detail=[{**row('호두11.5%',0,40),'pass_id':'detail_0'}]
        self.assertEqual(check_observation(o,{'lines':lines,'detail_lines':detail},'test')['allergens'],[])

    def test_formal_precaution_conflicts_with_positive_ingredient(self):
        o=observation();o['ingredient_mentions']=[mention('탈지분유')]
        o['allergen_declarations']=[{'allergen':'우유','kind':'MAY_CONTAIN','evidence_text':'우유 혼입가능'}]
        r=check_observation(o,{'lines':[row('원재료명',0,0),row('탈지분유',0,40),row('우유 혼입가능',0,90)]},'test')
        self.assertEqual(r['allergens'],[])
        self.assertTrue(any(x['status']=='CONFLICT' for x in r['evidence']))

    def test_speech_preserves_actual_component_and_percentage_source(self):
        r=check('탈지분유10%',[mention('탈지분유','composition_statement','탈지분유10%',10)],heading='원료구성')
        r['values']['product_name']='개발예시'
        result=describe([r],Profile(allergens=['우유']))
        self.assertIn('탈지분유',result['speech']);self.assertIn('10퍼센트',result['speech'])
        self.assertNotIn('우유가10',result['speech'].replace(' ',''))
        self.assertEqual(result['allergen_results'][0]['source_kind'],'composition_statement')

    def test_schema_does_not_allow_nonpositive_composition(self):
        for value in [None,0,-1,101]:
            with self.assertRaises(ValueError):IngredientMention(ingredient_text='호두',source_kind='composition_statement',evidence_text='호두',percent=value)

    def test_brand_only_names_cannot_identify_two_products(self):
        for name in ['닥터유','오리온','Dr.You','WPI']:
            self.assertFalse(same_product({'values':{'product_name':name}},{'values':{'product_name':name}}))

    def test_supported_component_does_not_trigger_redundant_detail(self):
        o=observation();o['ingredients']={'status':'visible','value':'탈지분유','evidence_text':'탈지분유'}
        o['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유 함유'}]
        fact={'observation':o,'image_id':'test','ocr':{'engine':'test','lines':[row('원재료명',0,0),row('탈지분유',0,40)]}}
        with patch('eyes.pipeline.read_image',side_effect=AssertionError('already supported')):
            self.assertEqual(verify_with_detail(fact,b'bytes')['verified']['allergens'][0]['allergen'],'우유')


if __name__=='__main__':unittest.main()
