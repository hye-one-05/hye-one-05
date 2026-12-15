from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.personalization import Profile,describe


class ExplanationLengthTests(unittest.TestCase):
    def test_short_keeps_all_personal_and_uncertain_information(self):
        fact={'values':{'product_name':'예시상품','net_quantity':'50g','ingredients':'카페인'},
              'allergens':[{'allergen':'우유','kind':'CONTAINS'},{'allergen':'밀','kind':'MAY_CONTAIN'}],
              'sugar':{'value_g':2,'basis':'50g당'},'evidence':[]}
        kwargs={'allergens':['우유','밀','땅콩'],'avoid_ingredients':['카페인'],'sugar_limit_g_per_100g':10}
        normal=describe([fact],Profile(**kwargs));short=describe([fact],Profile(**kwargs,explanation_length='short'))
        for key in ['allergen_results','sugar','needs_additional_image','requested_region']:
            self.assertEqual(normal[key],short[key])
        for text in ['우유의 함유','밀의 혼입','땅콩 관련 전체','카페인','50g당','100그램당 4그램','기준 이하','추가 사진']:
            self.assertIn(text,short['speech'])
        self.assertLess(len(short['speech']),len(normal['speech']))

    def test_missing_name_warning_remains_in_short_mode(self):
        fact={'values':{},'allergens':[],'sugar':None,'evidence':[]}
        self.assertIn('상품명을 확실하게 확인하지 못했습니다',describe([fact],Profile(explanation_length='short'))['speech'])

    def test_unknown_length_is_rejected(self):
        with self.assertRaises(ValueError):Profile(explanation_length='arbitrary')

    def test_missing_avoid_evidence_requests_ingredients(self):
        fact={'values':{'product_name':'예시상품'},'allergens':[],'sugar':None,'evidence':[]}
        result=describe([fact],Profile(avoid_ingredients=['카페인']))
        self.assertTrue(result['needs_additional_image'])
        self.assertEqual(result['requested_region'],'원재료 표시')


if __name__=='__main__':unittest.main()
