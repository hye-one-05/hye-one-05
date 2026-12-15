"""Model observations, before OCR evidence checking or personalization."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ObservedText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["visible", "not_visible", "unreadable"]
    value: str | None
    evidence_text: str | None

    @model_validator(mode="after")
    def require_evidence(self):
        if self.status == "visible":
            if not self.value or not self.evidence_text:
                raise ValueError("Visible text requires a value and evidence.")
        elif self.value is not None or self.evidence_text is not None:
            raise ValueError("Unconfirmed text must have null value and evidence.")
        return self


class AllergenDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allergen: str = Field(min_length=1)
    kind: Literal["CONTAINS", "MAY_CONTAIN"]
    evidence_text: str = Field(min_length=1)


class IngredientMention(BaseModel):
    """Literal ingredient observation, distinct from a formal allergen notice."""
    model_config = ConfigDict(extra='forbid')
    ingredient_text: str = Field(min_length=1)
    source_kind: Literal['ingredient_table', 'composition_statement']
    evidence_text: str = Field(min_length=1)
    percent: float | None = Field(ge=0, le=100)

    @model_validator(mode='after')
    def require_composition_ratio(self):
        if self.source_kind=='composition_statement' and (self.percent is None or self.percent<=0):
            raise ValueError('A positive composition statement needs a percentage above zero.')
        return self


class SugarObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["visible", "not_visible", "unreadable"]
    value_g: float | None = Field(ge=0)
    basis: str | None
    evidence_text: str | None

    @model_validator(mode="after")
    def require_unit_basis_and_evidence(self):
        values = (self.value_g, self.basis, self.evidence_text)
        if self.status == "visible":
            if self.value_g is None or not self.basis or not self.evidence_text:
                raise ValueError("Sugar requires a value, basis and evidence.")
        elif any(value is not None for value in values):
            raise ValueError("Unconfirmed sugar must use null, never zero.")
        return self


class ProductObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_name: ObservedText
    net_quantity: ObservedText
    ingredients: ObservedText
    allergen_label_status: Literal["readable", "partly_readable", "not_visible", "unreadable"]
    allergen_declarations: list[AllergenDeclaration]
    ingredient_mentions: list[IngredientMention] = Field(default_factory=list)
    sugar: SugarObservation
    needs_additional_image: bool
    requested_region: str | None
    variant_ambiguous: bool = False
    identity_conflict: bool = False
    ambiguity_note: str | None = None

    @model_validator(mode="after")
    def keep_missing_labels_unknown(self):
        if self.allergen_label_status in {"not_visible", "unreadable"} and self.allergen_declarations:
            raise ValueError("An unseen allergen label cannot supply declarations.")
        missing = (
            self.allergen_label_status != "readable"
            or self.ingredients.status != "visible"
            or self.sugar.status != "visible"
        )
        if missing and not self.needs_additional_image:
            raise ValueError("Missing label information needs an additional image.")
        if self.needs_additional_image and not self.requested_region:
            raise ValueError("Specify which region is needed.")
        if not self.needs_additional_image and self.requested_region is not None:
            raise ValueError("Do not request a region when another image is unnecessary.")
        return self
