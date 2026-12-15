"""Promotional taste text cannot confirm or silently change a specific variant."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.front_vision import suggest_front
from eyes.narration import capture_copy
from eyes.product_db import load_products


def field(value):
    return {'status':'visible' if value else 'not_visible','value':value,'evidence_text':value}


def observation(name,flavour,quantity='190ml'):
    return {'product_name':field(name),'brand':field(None),'flavour':field(flavour),
        'net_quantity':field(quantity),'package_type':'food_package','multiple_products':False,'foreign_market':False}


class GenericFlavourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        template=next(p for p in load_products() if p.match_policy=='front_ocr_or_barcode')
        cls.products=[template.model_copy(update={'id':'generic-test-'+str(i),'name':'고운두유'+taste,
            'aliases':['고운두유'+taste],'family':'고운두유','variant':None,'quantity':'190ml'})
            for i,taste in enumerate(['아몬드호두','검은콩','초코','치즈'])]

    def test_generic_advertising_is_an_unconfirmed_literal_family_candidate(self):
        for flavour in ['고소한맛','국산콩과 견과의 고소한맛','부드러운 맛!']:
            with self.subTest(flavour=flavour):
                source=observation('고운두유',flavour)
                original=copy.deepcopy(source)
                result=suggest_front(source,self.products)
                self.assertEqual(len(result),4)
                self.assertTrue(all(item['variant_unconfirmed'] for item in result))
                self.assertTrue(all(item['candidate_source']=='vlm_front' for item in result))
                self.assertTrue(all(not {'product','verified','allergen_results','declarations'}.intersection(item) for item in result))
                self.assertEqual(source,original)

    def test_specific_flavours_keep_strict_matching(self):
        for flavour,expected in [('초코',['고운두유초코']),('치즈',['고운두유치즈']),
                ('아몬드',['고운두유아몬드호두']),('호두',['고운두유아몬드호두']),
                ('딸기',[]),('고소한초코맛',[]),('고소한아몬드맛',[]),('부드러운피스타치오맛',[])]:
            with self.subTest(flavour=flavour):
                result=suggest_front(observation('고운두유',flavour),self.products)
                self.assertEqual(sorted(x['name'] for x in result),sorted(expected))
                self.assertFalse(any(x.get('variant_unconfirmed') for x in result))

    def test_generic_fallback_does_not_relax_wrong_quantity_or_fuzzy_names(self):
        self.assertEqual(suggest_front(observation('고운두유','고소한맛','999g'),self.products),[])
        typo=observation('고운두유아몬드호도','고소한맛')
        self.assertEqual(suggest_front(typo,self.products),[])
        typo['flavour']=field(None)
        self.assertTrue(suggest_front(typo,self.products))

    def test_generic_phrase_does_not_erase_specific_variant_in_product_name(self):
        chocolate=[self.products[2]]
        self.assertEqual(suggest_front(observation('고운두유아몬드','견과의고소한맛'),chocolate),[])

    def test_unknown_flavour_stays_a_manual_list_without_food_decisions(self):
        result=suggest_front(observation('고운두유',None),self.products)
        self.assertIsInstance(result,list)
        self.assertTrue(result)
        self.assertTrue(all(x['candidate_source']=='vlm_front' for x in result))
        self.assertTrue(all(not {'product','verified','allergen_results','declarations'}.intersection(item) for item in result))

    def test_voice_explains_unconfirmed_variant_without_ingredient_inference(self):
        candidates=suggest_front(observation('고운두유','국산콩과견과의고소한맛'),self.products)
        result=capture_copy({'front_candidates':candidates,'product_name':None,
            'allergen_results':[{'allergen':'땅콩','decision':'UNKNOWN'}],
            'catalog_lookup':{'status':'not_found'},'capture_guidance':{'missing_fields':['quantity']}})
        self.assertIn('상품명으로 후보',result['speech'])
        self.assertIn('맛은 아직 확인하지 못했어요',result['speech'])
        self.assertIn('상품 앞면을 다시',result['speech'])
        self.assertEqual(result['allergen_results'],[{'allergen':'땅콩','decision':'UNKNOWN'}])
        self.assertIsNone(result['product_name'])
        for unsafe in ['견과 함유','땅콩 함유','안전합니다']:
            self.assertNotIn(unsafe,result['speech'])


if __name__=='__main__':
    unittest.main()
