import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pydantic import ValidationError
from eyes.schemas import ObservedText, ProductObservation, SugarObservation


class ObservationPolicyTests(unittest.TestCase):
    def test_unseen_sugar_is_null_not_zero(self):
        with self.assertRaises(ValidationError):
            SugarObservation(status="not_visible", value_g=0, basis=None, evidence_text=None)

    def test_actual_zero_requires_and_accepts_basis(self):
        value = SugarObservation(status="visible", value_g=0, basis="100mL당", evidence_text="100mL당 당류 0g")
        self.assertEqual(value.value_g, 0)

    def test_visible_text_without_evidence_rejected(self):
        with self.assertRaises(ValidationError):
            ObservedText(status="visible", value="우유 함유", evidence_text=None)

    def test_missing_allergen_area_cannot_become_a_confirmed_declaration(self):
        unseen = {"status": "not_visible", "value": None, "evidence_text": None}
        with self.assertRaises(ValidationError):
            ProductObservation(
                product_name=unseen, net_quantity=unseen, ingredients=unseen,
                allergen_label_status="not_visible",
                allergen_declarations=[{"allergen": "우유", "kind": "CONTAINS", "evidence_text": "우유 함유"}],
                sugar={"status": "not_visible", "value_g": None, "basis": None, "evidence_text": None},
                needs_additional_image=True, requested_region="원재료 및 알레르기 표시",
            )


if __name__ == "__main__":
    unittest.main()
