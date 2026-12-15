import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.narration import refine
from eyes.personalization import Profile


def result(mode='label',decision='CONTAINS'):
    return {'source_mode':mode,'product_name':'시험 상품','net_quantity':'200ml',
            'allergen_results':[{'allergen':'우유','decision':decision}],
            'avoid_results':[],'sugar':None,'needs_additional_image':True,'requested_region':'원재료·알레르기 표시'}


class VoiceCopyTests(unittest.TestCase):
    def speak(self,r,profile=None):return refine(r,profile or Profile(allergens=['우유']),[{'ocr':{'lines':[]},'image_id':'test'}])

    def test_known_product_and_facts_precede_one_current_label_caution(self):
        out=self.speak(result('catalog'))
        self.assertTrue(out['speech'].startswith('상품 DB에서 확인한 시험 상품'))
        self.assertRegex(out['speech'],r'우유(?:의)? 함유 표시')
        self.assertLess(out['speech'].index('함유 표시'),out['speech'].index('주의해 주세요'))
        self.assertEqual(out['speech'].count('주의해 주세요'),1)

    def test_unknown_is_not_an_absence_or_safety_claim(self):
        out=self.speak(result(decision='UNKNOWN'))
        self.assertIn('확인이 어려우니 주의해 주세요',out['speech'])
        self.assertEqual(out['speech'].count('주의해 주세요'),1)
        self.assertNotIn('발견되지 않았습니다',out['speech']);self.assertNotIn('안전합니다',out['speech'])
        self.assertEqual(out['allergen_results'][0]['decision'],'UNKNOWN')

    def test_precaution_is_not_direct_containment(self):
        out=self.speak(result(decision='MAY_CONTAIN'))
        self.assertIn('혼입 가능성',out['speech'])
        self.assertNotIn('함유 표시',out['speech'])

    def test_no_invitation_to_unimplemented_question_or_comparison(self):
        out=self.speak(result())
        for word in ['질문해','비교하겠습니다','안내해 드릴까요']:self.assertNotIn(word,out['speech'])

    def test_compound_ingredient_ratio_survives_copy_change(self):
        r=result();r['allergen_results']=[{'allergen':'땅콩','decision':'CONTAINS','source_kind':'composition_statement','ingredient_text':'볶음땅콩분태','percent':12.5}]
        out=self.speak(r);self.assertIn('볶음땅콩분태',out['speech']);self.assertIn('12.5퍼센트',out['speech'])

    def test_no_preference_match_when_nutrition_basis_differs(self):
        r=result();r['sugar']={'value_g':5,'basis':'200ml당'}
        out=self.speak(r,Profile(sugar_limit_g_per_100g=10))
        self.assertIn('부피 표시라',out['speech']);self.assertNotIn('기준 이하',out['speech'])
        self.assertEqual(out['sugar_comparison']['reason'],'volume_basis')

    def test_narration_does_not_mutate_decisions(self):
        r=result();original=copy.deepcopy(r['allergen_results']);out=self.speak(r)
        self.assertEqual(out['allergen_results'],original)

    def test_pending_quantity_asks_for_real_text_without_catalog_food_claims(self):
        r={'source_mode':'capture_request','front_candidates':[{'id':'candidate'}],
           'catalog_lookup':{'status':'identity_incomplete'},'capture_guidance':{'missing_fields':['quantity']},
           'allergen_results':[{'allergen':'우유','decision':'UNKNOWN'}]}
        out=self.speak(r)
        self.assertIn('용량 표시',out['speech']);self.assertIn('g 또는 mL',out['speech'])
        self.assertNotIn('우유의 함유',out['speech']);self.assertEqual(out['allergen_results'][0]['decision'],'UNKNOWN')


if __name__=='__main__':unittest.main()
