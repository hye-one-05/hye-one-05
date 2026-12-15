import copy,sys,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes import product_db as db
from eyes.identity_brands import brand_proof,literal_logo
from eyes.front_lookup import suggest


def row(text,x=10,y=10,w=80,h=28,confidence=.99,id='A'):
    return {'text':text,'confidence':confidence,'id':id,'polygon':[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}


class BrandIdentityTests(unittest.TestCase):
    def setUp(self):
        self.p=next(p for p in db.load_products() if p.name=='바나나라떼')
        self.p.source.retrieved_at=datetime.now(timezone.utc)

    def lookup(self,logo):
        lines=[row('바나나라떼',y=120,id='N'),row('200ml',y=170,id='Q'),*logo]
        return db.lookup(db.identity({'lines':lines}),[self.p])

    def test_exact_observed_brand_name_and_quantity_confirm_generic_name(self):
        result=self.lookup([row('우유2U')]);self.assertEqual(result['product']['id'],self.p.id)
        self.assertEqual(result['method'],'front_ocr_enrolled_brand_name_quantity')
        self.assertEqual(result['identity_evidence']['brand_proof']['brand'],'우유2U')

    def test_split_logo_must_be_literal_and_spatially_connected(self):
        result=self.lookup([row('우유',w=60),row('2U',x=65,w=40,id='B')])
        self.assertEqual(result['product']['id'],self.p.id)
        self.assertIsNone(self.lookup([row('우유'),row('2U',x=700,y=500,id='B')])['product'])

    def test_name_quantity_without_brand_still_require_confirmation(self):
        self.assertIsNone(self.lookup([])['product'])

    def test_low_confidence_and_similar_glyphs_are_not_brands(self):
        for value in [row('우유2U',confidence=.89),row('우유20'),row('우유2'),row('우유'),row('우유2U웰바디')]:
            self.assertIsNone(self.lookup([value])['product'],value)

    def test_wrong_manufacturer_cannot_use_enrolled_brand(self):
        p=self.p.model_copy(deep=True);p.manufacturer='다른회사';p.brand='다른회사'
        self.assertIsNone(brand_proof(p,[row('우유2U')]))

    def test_quantity_and_other_flavour_guards_are_unchanged(self):
        for values in [('바나나라떼','300ml','우유2U'),('바나나라떼','200ml','우유2U','초코')]:
            obs=db.identity({'lines':[row(v,y=i*40,id=str(i)) for i,v in enumerate(values)]})
            self.assertIsNone(db.lookup(obs,[self.p])['product'])

    def test_missing_registry_fails_closed(self):
        with patch('eyes.identity_brands.PATH',Path('does-not-exist-brand-registry')):
            self.assertIsNone(self.lookup([row('우유2U')])['product'])

    def test_held_source_cannot_be_bypassed_with_a_brand(self):
        obs=db.identity({'lines':[row('바나나라떼'),row('200ml',y=100),row('우유2U',y=200)]})
        guard=[{'normalized_name':'바나나라떼','quantity':'200ml','eligible_ids':[]}]
        self.assertIsNone(suggest(obs,[self.p],guard=guard)['product'])

    def test_same_name_other_manufacturer_does_not_override_observed_brand(self):
        p=self.p.model_copy(deep=True);p.id='different-company-latte';p.manufacturer='다른회사';p.brand='다른회사'
        obs=db.identity({'lines':[row('바나나라떼'),row('200ml',y=100),row('우유2U',y=200)]})
        self.assertEqual(db.lookup(obs,[self.p,p])['product']['id'],self.p.id)


if __name__=='__main__':unittest.main()
