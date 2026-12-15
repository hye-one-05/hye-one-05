"""One identity vocabulary must both preserve aliases and block other flavours."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes import front_vision, product_db
from eyes.front_lookup import FLAVOUR_GROUPS, marker_conflict, suggest


def ocr(*texts):
    return product_db.identity({'lines': [{'text': text, 'confidence': .99, 'id': str(i),
        'polygon': [[0,i*30],[200,i*30],[200,i*30+20],[0,i*30+20]]} for i,text in enumerate(texts)]})


def observation(product, flavour):
    def field(value):
        return {'status': 'visible' if value else 'not_visible', 'value': value, 'evidence_text': value}
    return {'product_name': field(product.name), 'brand': field(None), 'flavour': field(flavour),
            'net_quantity': field(product.quantity), 'package_type': 'food_package',
            'multiple_products': False, 'foreign_market': False}


class FrontFlavourAliasesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products = product_db.load_products()

    def test_equivalent_spellings_match_in_both_directions(self):
        for group in FLAVOUR_GROUPS:
            for observed in group:
                for registered in group:
                    self.assertFalse(marker_conflict(observed, registered), (observed, registered))

    def test_every_chocolate_spelling_prevents_original_potato_auto_confirmation(self):
        p = next(p for p in self.products if p.name=='포카칩오리지널')
        for flavour in ['초코','초콜릿','쵸코']:
            self.assertIsNone(suggest(ocr(p.name,p.quantity,flavour), [p], guard=[]), flavour)

    def test_ocr_and_visual_candidates_share_chocolate_aliases(self):
        p = next(p for p in self.products if p.name=='허니 초콜릿 우유')
        for flavour in ['초코','초콜릿','쵸코']:
            result = suggest(ocr(p.name, p.quantity, flavour), [p], guard=[])
            self.assertTrue(result and (result['product'] or result['candidates']), flavour)
            visual = front_vision.suggest_front(observation(p, flavour), [p])
            self.assertEqual([x['id'] for x in visual], [p.id], flavour)
            self.assertTrue(all(x['candidate_source']=='vlm_front' for x in visual))

    def test_mixed_flavours_do_not_bypass_conflict_guard(self):
        chocolate = next(p for p in self.products if p.name=='허니 초콜릿 우유')
        onion = next(p for p in self.products if p.name=='알찬양파')
        for p in [chocolate, onion]:
            self.assertIsNone(suggest(ocr(p.name, p.quantity, '쵸코 어니언'), [p], guard=[]))
            self.assertEqual(front_vision.suggest_front(observation(p,'쵸코 어니언'), [p]), [])

    def test_other_flavour_and_quantity_filters_still_apply(self):
        p = next(p for p in self.products if p.name=='허니 초콜릿 우유')
        self.assertEqual(front_vision.suggest_front(observation(p,'딸기'), [p]), [])
        reading = observation(p,'쵸코')
        reading['net_quantity'] = {'status':'visible','value':'999g','evidence_text':'999g'}
        self.assertEqual(front_vision.suggest_front(reading, [p]), [])


if __name__=='__main__':
    unittest.main()
