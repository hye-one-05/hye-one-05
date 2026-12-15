import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.evidence import check_observation


def row(text,x,y,width=500,height=30):
    return {'id':f'{x}-{y}','text':text,'confidence':.99,'polygon':[[x,y],[x+width,y],[x+width,y+height],[x,y+height]]}


def observation():
    missing={'status':'not_visible','value':None,'evidence_text':None}
    return {'product_name':copy.deepcopy(missing),'net_quantity':copy.deepcopy(missing),'ingredients':copy.deepcopy(missing),
            'allergen_label_status':'readable','allergen_declarations':[],
            'sugar':{'status':'not_visible','value_g':None,'basis':None,'evidence_text':None},'variant_ambiguous':False}


class LabelEvidenceTests(unittest.TestCase):
    def test_same_row_label_must_precede_value_despite_small_y_shift(self):
        o=observation();o['sugar']={'status':'visible','value_g':10,'basis':'1봉지(50 g)당','evidence_text':'당류 10 g 10 %'}
        lines=[row('1봉지(50 g)당',0,0),row('10 g 10 %',650,10,150),row('당류',500,13,100)]
        result=check_observation(o,{'lines':lines},'test')
        self.assertEqual(result['sugar']['value_g'],10)

    def test_typo_in_another_material_can_keep_exact_requested_material(self):
        o=observation();quote='밀, 달걀, 호두, 복숭아, 토마토, 돼지고기 혼입가능'
        o['allergen_declarations']=[{'allergen':a,'kind':'MAY_CONTAIN','evidence_text':quote} for a in ['밀','달걀']]
        lines=[row('밀, 달갈, 호두, 복숭아, 토마토, 돼지고기',0,0),row('혼입가능 · 보관시 주의',0,27)]
        result=check_observation(o,{'lines':lines},'test')
        self.assertEqual(result['allergens'],[{'allergen':'밀','kind':'MAY_CONTAIN'}])
        self.assertEqual(result['evidence'][0]['support_method'],'nearby_ocr_context')

    def test_distant_marker_does_not_change_contains_to_precaution(self):
        o=observation();o['allergen_declarations']=[{'allergen':'우유','kind':'MAY_CONTAIN','evidence_text':'우유 혼입가능'}]
        result=check_observation(o,{'lines':[row('우유 함유',0,0),row('혼입가능',0,500)]},'test')
        self.assertEqual(result['allergens'],[])

    def test_material_only_in_model_quote_is_never_added(self):
        o=observation();o['allergen_declarations']=[{'allergen':'땅콩','kind':'MAY_CONTAIN','evidence_text':'밀, 달걀, 호두, 복숭아, 토마토, 땅콩 혼입가능'}]
        result=check_observation(o,{'lines':[row('밀, 달걀, 호두, 복숭아, 토마토 혼입가능',0,0)]},'test')
        self.assertEqual(result['allergens'],[])

    def test_negated_precaution_is_not_a_positive_declaration(self):
        o=observation();o['allergen_declarations']=[{'allergen':'우유','kind':'MAY_CONTAIN','evidence_text':'우유 혼입 가능성이 없습니다'}]
        result=check_observation(o,{'lines':[row('우유 혼입 가능성이 없습니다',0,0)]},'test')
        self.assertEqual(result['allergens'],[])

    def test_decimal_in_basis_cannot_be_erased(self):
        o=observation();o['sugar']={'status':'visible','value_g':1,'basis':'50.0g당','evidence_text':'당류 1g'}
        result=check_observation(o,{'lines':[row('500g당',0,0),row('당류 1g',0,50)]},'test')
        self.assertIsNone(result['sugar'])

    def test_grounded_list_uses_ocr_quote_without_model_only_material(self):
        o=observation();o['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유, 달걀, 땅콩, 대두 함유'}]
        result=check_observation(o,{'lines':[row('우유, 대두 함유',0,0)]},'test')
        self.assertEqual(result['allergens'],[{'allergen':'우유','kind':'CONTAINS'}])
        self.assertEqual(result['evidence'][0]['quote'],'우유, 대두 함유')
        self.assertEqual(result['evidence'][0]['support_method'],'ocr_list_context')

    def test_list_marker_in_another_column_cannot_supply_support(self):
        o=observation();o['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유, 대두, 밀 함유'}]
        result=check_observation(o,{'lines':[row('우유, 대두',0,0,200),row('함유',700,25,100)]},'test')
        self.assertEqual(result['allergens'],[])

    def test_contradictory_ocr_number_at_same_region_is_unknown(self):
        o=observation();o['sugar']={'status':'visible','value_g':1,'basis':'100g당','evidence_text':'당류 1g'}
        base=[row('100g당',0,0),row('당류 1g',0,50)]
        detail=[{**row('당류 7g',0,50),'pass_id':'detail_0'}]
        result=check_observation(o,{'lines':base,'detail_lines':detail},'test')
        self.assertIsNone(result['sugar'])
        self.assertEqual(result['evidence'][-1]['status'],'CONFLICT')

    def test_zero_is_valid_but_malformed_numbers_abstain(self):
        for token,value,expected in [('0',0,0),('1..0',1,None),('1,0',10,None)]:
            o=observation();o['sugar']={'status':'visible','value_g':value,'basis':'100g당','evidence_text':f'당류 {token}g'}
            result=check_observation(o,{'lines':[row('100g당',0,0),row(f'당류 {token}g',0,50)]},'test')
            self.assertEqual((result['sugar'] or {}).get('value_g'),expected)


if __name__=='__main__':unittest.main()
