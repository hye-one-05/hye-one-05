import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.evidence import check_observation
from eyes.personalization import Profile, describe, same_product


def line(text, y=0, x=0, confidence=.99):
    return {'id':f'{x}-{y}', 'text':text, 'confidence':confidence, 'polygon':[[x,y],[x+120,y],[x+120,y+24],[x,y+24]]}


def observation(quote='우유 함유', kind='CONTAINS', allergen='우유'):
    unseen={'status':'not_visible','value':None,'evidence_text':None}
    return {'product_name':copy.deepcopy(unseen),'net_quantity':copy.deepcopy(unseen),'ingredients':copy.deepcopy(unseen),
            'allergen_label_status':'readable','allergen_declarations':[{'allergen':allergen,'kind':kind,'evidence_text':quote}],
            'sugar':{'status':'not_visible','value_g':None,'basis':None,'evidence_text':None},'variant_ambiguous':False}


class EvidenceTests(unittest.TestCase):
    def test_explicit_contains(self):
        r=check_observation(observation(),{'lines':[line('우유 함유')]},'image')
        self.assertEqual(r['allergens'],[{'allergen':'우유','kind':'CONTAINS'}])

    def test_cross_contact_is_not_contains(self):
        r=check_observation(observation('우유를 사용한 제품과 같은 제조시설에서 제조'),{'lines':[line('우유를 사용한 제품과 같은 제조시설에서 제조')]},'image')
        self.assertEqual(r['allergens'],[])
        self.assertEqual(r['evidence'][0]['status'],'CONFLICT')

    def test_precaution_supported(self):
        text='우유를 사용한 제품과 같은 제조시설에서 제조'
        r=check_observation(observation(text,'MAY_CONTAIN'),{'lines':[line(text)]},'image')
        self.assertEqual(r['allergens'][0]['kind'],'MAY_CONTAIN')

    def test_low_confidence_is_not_confirmation(self):
        self.assertEqual(check_observation(observation(),{'lines':[line('우유 함유',confidence=.2)]},'image')['allergens'],[])

    def test_summary_heading_same_row_and_single_character_wheat(self):
        r=check_observation(observation('밀','CONTAINS','밀'),{'lines':[line('알러지 성분'),line('밀, 우유, 대두',x=150)]},'image')
        self.assertEqual(r['allergens'][0]['allergen'],'밀')

    def test_sugar_mismatch_rejected(self):
        o=observation();o['allergen_declarations']=[]
        o['sugar']={'status':'visible','value_g':10,'basis':'100g당','evidence_text':'당류 18g'}
        r=check_observation(o,{'lines':[line('100g당 당류 18g')]},'image')
        self.assertIsNone(r['sugar'])

    def test_absence_stays_unknown(self):
        result=describe([{'values':{'product_name':'상품A'},'allergens':[],'sugar':None,'evidence':[]}],Profile(allergens=['우유']))
        self.assertEqual(result['allergen_results'][0]['decision'],'UNKNOWN')
        self.assertNotIn('안전합니다',result['speech'])

    def test_critical_information_before_product_name(self):
        result=describe([{'values':{'product_name':'상품A'},'allergens':[{'allergen':'우유','kind':'CONTAINS'}],'sugar':None,'evidence':[]}],Profile(allergens=['우유']))
        self.assertTrue(result['speech'].startswith('등록하신 우유'))

    def test_similar_different_product_names_not_merged(self):
        self.assertFalse(same_product({'values':{'product_name':'무뚝뚝감자칩'}},{'values':{'product_name':'무뚝뚝고구마칩'}}))

    def test_different_package_quantities_not_merged(self):
        self.assertFalse(same_product({'values':{'product_name':'상품A','net_quantity':'80g'}},{'values':{'product_name':'상품A','net_quantity':'167g'}}))


if __name__=='__main__':unittest.main()
