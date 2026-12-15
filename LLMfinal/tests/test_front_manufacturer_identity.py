"""Literal source manufacturer proof must not weaken flavour/size safeguards."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes import product_db
from eyes.front_lookup import suggest
from eyes.identity_brands import literal_manufacturer_proof


def observed(*items):
    return product_db.identity({'lines': [
        {'id': str(i), 'text': text, 'confidence': confidence,
         'polygon': [[0, i*35], [200, i*35], [200, i*35+25], [0, i*35+25]]}
        for i, (text, confidence) in enumerate(items)]})


class ManufacturerIdentityTests(unittest.TestCase):
    def setUp(self):
        self.p = next(p for p in product_db.load_products() if p.name == '포스틱')
        self.p.source.retrieved_at = datetime.now(timezone.utc)

    def lookup(self, *lines):
        return suggest(observed(*[(line, .99) for line in lines]), [self.p], guard=[])

    def test_complete_observed_manufacturer_name_and_quantity_can_confirm_short_name(self):
        result = self.lookup('농심', '포스틱', '84g')
        self.assertEqual(result['product'].id, self.p.id)
        self.assertEqual(result['method'], 'front_ocr_source_manufacturer_name_quantity')
        self.assertEqual(result['evidence']['manufacturer_proof']['manufacturer'], '농심')

    def test_manufacturer_without_full_product_name_or_quantity_is_not_enough(self):
        for lines in [('농심', '84g'), ('농심', '포스틱'), ('농심', '포스팀', '84g')]:
            result = self.lookup(*lines)
            self.assertFalse(result and result['product'], lines)

    def test_low_confidence_or_longer_company_does_not_supply_manufacturer(self):
        for text, confidence in [('농심', .94), ('농', .99), ('농심켈로그', .99), ('농심 맛있는 과자', .99)]:
            result = suggest(observed(('포스틱', .99), ('84g', .99), (text, confidence)), [self.p], guard=[])
            self.assertFalse(result and result['product'], (text, confidence))

    def test_wrong_size_flavour_and_extra_soft_size_remain_blocked(self):
        for lines in [('농심', '포스틱', '90g'), ('농심', '포스틱', '84g', '마라맛'),
                      ('농심', '포스틱', '84g', '양파')]:
            result = self.lookup(*lines)
            self.assertFalse(result and result['product'], lines)
        result = suggest(observed(('농심', .99), ('포스틱', .99), ('84g', .99), ('90g', .8)), [self.p], guard=[])
        self.assertFalse(result and result['product'])

    def test_missing_or_mismatched_source_record_cannot_supply_manufacturer(self):
        lines = observed(('농심', .99))['lines']
        for record in [{}, {self.p.source.sha256: {'record': {'manufacture': '농심', 'prdlstNm': '다른상품'}}},
                       {self.p.source.sha256: {'record': {'manufacture': '다른회사', 'prdlstNm': self.p.name}}}]:
            with patch('eyes.identity_brands._manufacturer_sources', return_value=record):
                self.assertIsNone(literal_manufacturer_proof(self.p, lines))

    def test_factory_or_address_is_not_shortened_into_a_consumer_brand(self):
        for name in ['농심 부산공장', '농심_부산광역시', '농심/부산', '부산공장']:
            p = self.p.model_copy(deep=True)
            p.manufacturer = name
            self.assertIsNone(literal_manufacturer_proof(p, observed(('농심', .99))['lines']))

    def test_unknown_longer_registered_variant_prevents_automatic_identity(self):
        guard = [{'normalized_name': '포스틱제로', 'quantity': '84g', 'eligible_ids': []}]
        result = suggest(observed(('농심', .99), ('포스틱제로', .99), ('84g', .99)), [self.p], guard=guard)
        self.assertFalse(result and result['product'])

    def test_literal_yangpa_and_onion_guard_is_symmetric(self):
        p = next(p for p in product_db.load_products() if p.name == '포카칩오리지널')
        for flavour in ['양파', '어니언', 'Onion']:
            self.assertIsNone(suggest(observed((p.name, .99), (p.quantity, .99), (flavour, .99)), [p], guard=[]))


if __name__ == '__main__':
    unittest.main()
