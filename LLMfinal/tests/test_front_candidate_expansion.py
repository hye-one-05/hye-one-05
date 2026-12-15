"""Printed identity recovery may suggest candidates, never fabricate certainty."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes import product_db
from eyes.front_lookup import suggest


def observed(*values):
    lines=[{'id':str(i),'text':text,'confidence':confidence,
            'polygon':[[0,i*30],[200,i*30],[200,i*30+25],[0,i*30+25]]}
           for i,(text,confidence) in enumerate(values)]
    return product_db.identity({'lines':lines})


class CandidateExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products=product_db.load_products()

    def product(self,name):return next(p for p in self.products if p.name==name)

    def ids(self,result):return [p['id'] for p in (result or {}).get('candidates',[])]

    def test_onion_in_english_does_not_contradict_literal_yangpa(self):
        p=self.product('알찬양파')
        result=suggest(observed(('알찬양파',.99),('Big Onion Snack',.98)),[p],guard=[])
        self.assertIn(p.id,self.ids(result));self.assertIsNone(result['product'])

    def test_onion_still_conflicts_with_potato_original(self):
        p=self.product('포카칩오리지널')
        result=suggest(observed((p.name,.99),('Onion',.99),(p.quantity,.99)),[p],guard=[])
        self.assertIsNone(result)

    def test_short_hangul_typo_is_candidate_only_even_with_exact_quantity(self):
        p=self.product('포스틱')
        result=suggest(observed(('포스팀',.77),(p.quantity,.99)),[p],guard=[])
        self.assertIn(p.id,self.ids(result));self.assertIsNone(result['product'])

    def test_reversed_complete_pieces_are_candidate_only(self):
        p=self.product('알찬감자')
        result=suggest(observed(('감자',.99),('알찬',.99),(p.quantity,.99)),[p],guard=[])
        self.assertIn(p.id,self.ids(result));self.assertIsNone(result['product'])

    def test_low_confidence_or_incomplete_piece_does_not_become_exact(self):
        p=self.product('알찬감자')
        result=suggest(observed(('감자',.99),('알',.99),(p.quantity,.99)),[p],guard=[])
        self.assertFalse(result and result['product'])

    def test_distinctive_last_word_can_retrieve_long_registered_name(self):
        p=self.product('초이스엘 부드럽고 달콤한 한입 쏙 딸기웨하스')
        result=suggest(observed(('딸기워하스',.92)),[p],guard=[])
        self.assertIn(p.id,self.ids(result));self.assertIsNone(result['product'])

    def test_quantity_and_unknown_flavour_conflicts_still_block_candidates(self):
        p=self.product('포스틱')
        for text in ['999g','마라맛 '+p.quantity]:
            result=suggest(observed(('포스팀',.80),(text,.99)),[p],guard=[])
            self.assertNotIn(p.id,self.ids(result))

    def test_specific_chocolate_equivalent_keeps_quantity_and_name_guards(self):
        p=self.product('허니 초콜릿 우유')
        result=suggest(observed((p.name,.99),('Chocolate',.99)),[p],guard=[])
        self.assertIn(p.id,self.ids(result));self.assertIsNone(result['product'])


if __name__=='__main__':unittest.main()
