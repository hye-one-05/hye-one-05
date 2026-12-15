"""Clipped identity text may suggest a product, but cannot establish its SKU."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes import product_db as db


def row(text, index=0, **flags):
    return {'id': str(index), 'text': text, 'confidence': .99,
            'polygon': [[0,index*30],[200,index*30],[200,index*30+20],[0,index*30+20]], **flags}


class FrontPartialIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = next(p for p in db.load_products()
                     if p.name=='오징어땅콩' and p.match_policy=='name_brand_quantity_or_barcode')

    def reading(self):
        return {'lines': [row('오리온'), row(self.p.name,1), row(self.p.quantity,2)]}

    def test_complete_identity_still_automatically_matches(self):
        result = db.lookup(db.identity(self.reading()), [self.p])
        self.assertEqual(result['product']['id'], self.p.id)

    def test_clipped_name_or_quantity_needs_manual_confirmation_in_every_direction(self):
        for side in ['left','right','top','bottom']:
            for index in [1,2]:
                with self.subTest(side=side, field=index):
                    reading = self.reading()
                    reading['lines'][index]['partial_'+side] = True
                    observed = db.identity(reading)
                    self.assertNotIn(reading['lines'][index], observed['lines'])
                    self.assertIn(reading['lines'][index], observed['front_lines'])
                    if index==2:
                        self.assertEqual(observed['quantities'], set())
                    result = db.lookup(observed, [self.p])
                    self.assertIsNone(result['product'])
                    self.assertIn(self.p.id, [c['id'] for c in result.get('front_candidates',[])])

    def test_partial_ocr_barcode_is_not_trusted_but_independent_decoder_is(self):
        product = next(p for p in db.load_products() if p.barcodes)
        barcode = product.barcodes[0]
        for side in ['left','right','top','bottom']:
            with self.subTest(side=side):
                reading = {'lines': [row(barcode, **{'partial_'+side:True})]}
                self.assertEqual(db.identity(reading)['barcodes'], [])
                observed = db.identity(reading, [barcode])
                self.assertEqual(observed['barcodes'], [barcode])
                self.assertEqual(db.lookup(observed,[product])['product']['id'], product.id)

    def test_clipped_high_confidence_export_warning_remains_a_block(self):
        for side in ['left','right','top','bottom']:
            with self.subTest(side=side):
                reading = self.reading()
                reading['lines'].append(row('수출용',3,**{'partial_'+side:True}))
                observed = db.identity(reading)
                self.assertNotIn('수출용', observed['text'])
                self.assertTrue(observed['foreign_market'])
                self.assertIsNone(db.lookup(observed,[self.p])['product'])

    def test_clipped_brand_is_not_in_the_automatic_name_match(self):
        reading = self.reading()
        reading['lines'][0]['partial_bottom'] = True
        observed = db.identity(reading)
        self.assertNotIn('오리온',observed['text'])
        self.assertIsNone(db.lookup(observed,[self.p])['product'])


if __name__=='__main__':
    unittest.main()
