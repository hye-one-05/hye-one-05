"""OCR-only observation candidates for the controlled rules baseline.

This module never reads pixels, a product database, profiles, model responses,
or reference annotations. Its output uses the same observation schema as VLM
extraction and still needs ``check_observation`` and ``describe``. OCR-derived
candidates are not independent corroboration of OCR or complete label coverage.
"""

from __future__ import annotations

import re
from collections import defaultdict

from .config import ALLERGENS
from .evidence import _kind, _known_list_token, _material_present, canonical_allergen, has_negative_declaration, reading_order
from .ingredient_evidence import (
    NEGATIVE,
    PRECAUTION,
    box,
    compact,
    found_terms,
    heading_for,
    invalid_ratio,
    ingredient_windows,
    ratio_in,
)
from .schemas import ProductObservation

VERSION = "ocr-rules-observation-v5.4"
_INGREDIENT_HEADING = re.compile(r"원재료명|원재료및함량|성분명및함량|원재료(?=[:：]|$)")
_ALLERGEN_HEADING = re.compile(r"알러지성분|알레르기성분|알레르기유발물질")
_SECTION = re.compile(r"^(?:영양정보|영양성분|알레르기|알러지|포장재질|품목보고번호|보관방법|소비기한)")
_NAME = re.compile(r"(?:제품명|상품명|품명)\s*[:：]?\s*(.+)")
_NAME_END = re.compile(r"\s*(?:총내용량|내용량|식품유형|식품의유형|원재료명|포장재질|소비기한|품목보고번호)\s*[:：]?")
_QUANTITY = re.compile(r"(?:총\s*내용량|내용량|중량)\s*[:：]?\s*(\d+(?:\.\d+)?\s*(?:kg|g|m[lL]|[lL]|그램|밀리리터)(?:\s*[×xX]\s*\d+)?)", re.I)
_BASIS = re.compile(
    r"(?<![\d.,])(?:1\s*(?:봉지|개|팩|회\s*제공량|회분)\s*\([^)]{1,25}\)\s*당"
    r"|(?:총\s*내용량\s*)?\d+(?:\.\d+)?\s*(?:g|m[lL]|그램|밀리리터)\s*(?:당|기준)"
    r"|(?:총\s*내용량|1\s*(?:봉지|개|팩|회\s*제공량|회분))\s*당)(?![가-힣A-Za-z])", re.I
)
_TOTAL_ENERGY_BASIS = re.compile(
    r"총\s*내용량\s*\d+(?:\.\d+)?\s*(?:g|m[lL]|그램|밀리리터)"
    r"\s*/\s*\d+(?:\.\d+)?\s*kcal(?![A-Za-z])", re.I
)
_SUGAR = re.compile(r"(?<![가-힣A-Za-z])당류\s*([\d.,]+)\s*g", re.I)
_GENERIC_FIELD = re.compile(r"^(?:제품명|상품명|품명|내용량|총내용량|중량|원재료.*|성분명.*|알러지.*|알레르기.*|주의.*|영양.*|보관.*|소비기한.*)$")
_NUTRITION_HEADING = re.compile(r"^영양(?:정보|성분(?:표)?)")
_NUTRIENT = re.compile(r"^(나트륨|탄수화물|당류|식이섬유|트랜스지방|포화지방|지방|콜레스테롤|단백질|칼슘)")
_NEXT_NUTRIENT = re.compile(r"나트륨|탄수화물|식이섬유|트랜스지방|포화지방|지방|콜레스테롤|단백질|칼슘")
_DECLARATION_MARKER = re.compile(r"혼입가능|같은(?:제조)?(?:시설|공장)|동일(?:제조)?(?:시설|공장)|함유할수|함유가능|함유")


def _unseen() -> dict:
    return {"status": "not_visible", "value": None, "evidence_text": None}


def _sugar_unseen(status: str = "not_visible") -> dict:
    return {"status": status, "value_g": None, "basis": None, "evidence_text": None}


def _groups(ocr: dict) -> list[list[dict]]:
    """Never combine different recognition passes into a synthetic sentence."""
    grouped = defaultdict(list)
    seen = set()
    for field in ("lines", "detail_lines", "allergen_lines", "ingredient_lines"):
        for line in ocr.get(field, []):
            if line.get("identity_only") or line.get("confidence", 0) < .55:
                continue
            if not line.get("text", "").strip() or not line.get("polygon"):
                continue
            key = (line.get("pass_id", "full"), line["text"], str(line["polygon"]))
            if key in seen:
                continue
            seen.add(key)
            grouped[key[0]].append(line)
    return [reading_order(lines) for lines in grouped.values()]


def _adjacent(first: dict, second: dict) -> bool:
    ax0, ay0, ax1, ay1 = box(first)
    bx0, by0, bx1, by1 = box(second)
    h = max(8, ay1 - ay0)
    overlap = min(ax1, bx1) - max(ax0, bx0)
    return -h * .4 <= by0 - ay1 <= h * 1.5 and overlap >= .6 * max(1, min(ax1 - ax0, bx1 - bx0))


def _same_row(first: dict, second: dict) -> bool:
    ax0, ay0, ax1, ay1 = box(first)
    bx0, by0, bx1, by1 = box(second)
    smaller = max(1, min(ay1 - ay0, by1 - by0))
    gap = max(0, max(ax0, bx0) - min(ax1, bx1))
    return (max(ay1 - ay0, by1 - by0) <= smaller * 2.5
            and gap <= smaller * 6
            and abs((ay0 + ay1 - by0 - by1) / 2) <= max(5, smaller * .45))


def _text(lines: list[dict]) -> str:
    return " ".join(line["text"].strip() for line in lines)


def _formal_materials(text: str) -> list[str]:
    return [name for name in ALLERGENS if _material_present(name, text)]


def _may_continue_list(text: str, *, incomplete: bool = False) -> bool:
    """A following marker can complete a list, not an unrelated ingredient row.

    One substituted character in another list token can preserve the context.
    This never repairs that token: declarations still require an exact literal
    material match in ``_formal_materials``, as in the common list verifier.
    """
    body = compact(text).lstrip("•·ㆍ.*-:：")
    body = re.sub(r"['\"“”‘’]", "", body)
    body = re.sub(r"^(?:이제품은|본제품은|이상품은)", "", body)
    body = re.sub(r"(?:을|를)?사용한제품과?$", "", body)
    body = re.sub(r"(?:을|를)$", "", body)
    body = re.sub(r"\([^)]*\)", "", body)
    tokens = [part for part in re.split(r"[,，·]", body) if part]
    known = set(ALLERGENS) | {"난류", "계란", "굴", "전복", "홍합", "아황산류"}
    allowed = lambda token: _known_list_token(token, known)
    if not tokens:
        return False
    # Wrapping can split the LAST list item (복숭 / 아). The whole word must
    # become literal before it can be emitted; a prefix never becomes a fact.
    return all(allowed(token) for token in tokens[:-1]) and (
        allowed(tokens[-1]) or incomplete and any(
            material.startswith(tokens[-1]) and material != tokens[-1]
            for material in known if len(tokens[-1]) >= 2 or len(tokens) > 1))


def _list_before_marker(text: str) -> bool:
    marker = _DECLARATION_MARKER.search(compact(text))
    return bool(marker and _may_continue_list(compact(text)[:marker.start()]))


def _declarations(groups: list[list[dict]]) -> tuple[list[dict], bool]:
    declarations = []
    seen = set()
    found_region = False
    for lines in groups:
        for index, first in enumerate(lines):
            if _ALLERGEN_HEADING.search(compact(first["text"])):
                found_region = True
            block = [first]
            kind = _kind(first["text"], block, lines)
            # An implicit heading-based CONTAINS must not hide an explicit
            # precaution marker at the end of a wrapped list.
            if (not _DECLARATION_MARKER.search(compact(first["text"]))
                    and not NEGATIVE.search(compact(first["text"]))
                    and not has_negative_declaration(first["text"])
                    and _may_continue_list(first["text"], incomplete=True)):
                trial = [first]
                for following in lines[index + 1:]:
                    ax0, _, ax1, _ = box(first); bx0, _, bx1, _ = box(following)
                    if min(ax1,bx1)-max(ax0,bx0) < .6*max(1,min(ax1-ax0,bx1-bx0)):
                        if _same_row(trial[-1],following):break
                        continue
                    if (not _adjacent(trial[-1], following) or _SECTION.search(compact(following["text"]))
                            or _NAME.search(following["text"]) or _QUANTITY.search(following["text"])
                            or _INGREDIENT_HEADING.search(compact(following["text"]))):
                        break
                    trial.append(following)
                    combined = _text(trial)
                    if NEGATIVE.search(compact(combined)) or has_negative_declaration(combined):
                        block, kind = trial, None
                        break
                    if _DECLARATION_MARKER.search(compact(combined)):
                        proposed = _kind(combined, trial, lines)
                        if proposed and _list_before_marker(combined):
                            block, kind = trial, proposed
                        break
                    if len(trial)>=8 or not _may_continue_list(combined, incomplete=True):
                        break
            quote = _text(block)
            if kind is None or NEGATIVE.search(compact(quote)) or has_negative_declaration(quote):
                continue
            for material in _formal_materials(quote):
                if any(invalid_ratio(quote, term) for term, allergen in found_terms(quote) if allergen == material):
                    continue
                key = (material, kind, quote)
                if key not in seen:
                    seen.add(key)
                    declarations.append({"allergen": canonical_allergen(material), "kind": kind, "evidence_text": quote})
                    found_region = True
    return declarations, found_region


def _ingredient_candidates(groups: list[list[dict]]) -> tuple[dict, list[dict]]:
    paragraphs = []
    mentions = []
    seen = set()
    for lines in groups:
        section = []
        for line in ingredient_windows(lines):
            text = line["text"]
            plain = compact(text)
            if line["confidence"] < .85 or NEGATIVE.search(plain) or PRECAUTION.search(plain) or has_negative_declaration(text):
                continue
            if _SECTION.search(plain):
                continue
            heading = heading_for(line, lines, "ingredient_table")
            if heading and not line.get('_support_lines') and not _INGREDIENT_HEADING.fullmatch(plain.rstrip(":：")):
                section.append(line)
            for term, _allergen in found_terms(text):
                if invalid_ratio(text, term):
                    continue
                if line.get("partial_left") and plain.startswith(term):
                    continue
                if line.get("partial_right") and plain.endswith(term):
                    continue
                percent = ratio_in(text, term)
                composition_heading = heading_for(line, lines, "composition_statement")
                composition = percent is not None and (composition_heading or re.search(re.escape(term) + r".{0,35}%함유", plain))
                if not heading and not composition:
                    continue
                source = "composition_statement" if composition and not heading else "ingredient_table"
                key = (term, source, text, percent)
                if key in seen:
                    continue
                seen.add(key)
                mentions.append({"ingredient_text": term, "source_kind": source, "evidence_text": text,
                                 "percent": percent if source == "composition_statement" else None})
        if section:
            paragraphs.append(_text(section))
    # A single observation must not concatenate different recognition passes.
    if paragraphs:
        value = max(paragraphs, key=len)
        return {"status": "visible", "value": value, "evidence_text": value}, mentions
    return _unseen(), mentions


def _named_fields(groups: list[list[dict]]) -> tuple[dict, dict, bool]:
    names = {}
    quantities = {}
    def add_name(value, quote, line):
        key = compact(value)
        # Repeated OCR of the same physical name can omit decorative ! marks.
        # Keep every letter/number and require overlapping source pixels; this
        # does not relax product identity matching elsewhere in the service.
        decoration_key = key.replace('!', '').replace('！', '')
        for prior_key, (_, _, prior_line) in names.items():
            if prior_key == key:
                return
            if prior_key.replace('!', '').replace('！', '') != decoration_key:
                continue
            ax0, ay0, ax1, ay1 = box(line)
            bx0, by0, bx1, by1 = box(prior_line)
            intersection = max(0, min(ax1, bx1)-max(ax0, bx0)) * max(0, min(ay1, by1)-max(ay0, by0))
            if intersection / max(1, min((ax1-ax0)*(ay1-ay0), (bx1-bx0)*(by1-by0))) >= .6:
                return
        names[key] = (value, quote, line)
    for lines in groups:
        for index, line in enumerate(lines):
            if line["confidence"] < .85 or any(line.get('partial_'+side) for side in ('left','right','top','bottom')):
                continue
            text = line["text"].strip()
            name = _NAME.search(text)
            if name:
                value = _NAME_END.split(name[1],maxsplit=1)[0].strip(" :：|")
                if value:
                    add_name(value, text, line)
            if re.fullmatch(r"(?:제품명|상품명|품명)\s*[:：]?", text) and index + 1 < len(lines):
                following = lines[index + 1]
                if following["confidence"] >= .85 and not any(following.get('partial_'+side) for side in ('left','right','top','bottom')) and (_same_row(line, following) or _adjacent(line, following)) and not _SECTION.search(compact(following["text"])):
                    value = _NAME_END.split(following["text"],maxsplit=1)[0].strip(" :：|")
                    if value:add_name(value, _text([line, following]), following)
            quantity = _QUANTITY.search(text)
            if quantity:
                quantities.setdefault(compact(quantity[1]).lower(), (quantity[1], text))
    def observed(candidates):
        if len(candidates) != 1:
            return _unseen()
        value, quote, *_ = next(iter(candidates.values()))
        return {"status": "visible", "value": value, "evidence_text": quote}
    return observed(names), observed(quantities), len(names) > 1 or len(quantities) > 1


def _panel_bases(line: dict, lines: list[dict]) -> tuple[bool, dict]:
    """Use a single connected nutrition table, never a whole-image basis.

    A right-aligned serving header can govern several columns in the same
    table. At least three distinct nutrient labels must connect to a visible
    nutrition heading; oversized front-of-pack typography cannot join them.
    Multiple possible tables or competing bases abstain.
    """
    complete = lambda item: item['confidence'] >= .85 and not any(
        item.get('partial_' + side) for side in ('left', 'right', 'top', 'bottom'))
    headings = [item for item in lines if complete(item) and _NUTRITION_HEADING.search(compact(item["text"]))]
    panels = []
    for heading in headings:
        hx0, hy0, hx1, hy1 = box(heading)
        h = max(8, hy1 - hy0)
        _, sy0, _, _ = box(line)
        if not hy0 <= sy0 <= hy1 + h * 18:
            continue
        anchors = [item for item in lines if complete(item)
                   and (_NUTRIENT.search(compact(item["text"]))
                        or _BASIS.search(item["text"]) or _TOTAL_ENERGY_BASIS.search(item["text"])
                        or compact(item["text"]) in {'총', '내용량당'})
                   and hy1 - h * .5 <= box(item)[1] <= hy1 + h * 18
                   and h * .4 <= box(item)[3] - box(item)[1] <= h * 2]
        connected = [heading]
        pending = list(anchors)
        while pending:
            added = []
            for candidate in pending:
                if any(_same_row(member, candidate) or _adjacent(member, candidate)
                       or _adjacent(candidate, member) for member in connected):
                    connected.append(candidate)
                    added.append(candidate)
            if not added:
                break
            pending = [item for item in pending if item not in added]
        nutrients = [item for item in connected[1:] if _NUTRIENT.search(compact(item["text"]))]
        if line not in nutrients or len({_NUTRIENT.search(compact(item["text"]))[1] for item in nutrients}) < 3:
            continue
        left = min(box(item)[0] for item in connected)
        right = max(box(item)[2] for item in connected)
        first_row = min(box(item)[1] for item in nutrients)
        # Another header inside this connected region creates a second table.
        if any(other is not heading and hy0 < box(other)[1] <= sy0
               and max(left, box(other)[0]) <= min(right, box(other)[2]) for other in headings):
            continue
        bases = {}
        headers = []
        for candidate in lines:
            x0, y0, x1, _ = box(candidate)
            if (complete(candidate) and hy0 - h * .5 <= y0 <= first_row + h * .5
                    and left - h <= x0 <= right and x1 - x0 <= right - left + h * 2):
                headers.append(candidate)
                # Joining only spatially connected header cells also supports
                # the literal split '총' / '내용량당'. Never join OCR passes.
                row = sorted([other for other in lines if complete(other)
                              and _same_row(candidate, other)
                              and left - h <= box(other)[0] <= right], key=lambda item: box(item)[0])
                header = _text(row)
                for basis in _BASIS.finditer(header):
                    bases.setdefault(compact(basis[0]).lower(), basis[0])
                for cell in row:
                    total = _TOTAL_ENERGY_BASIS.fullmatch(cell['text'].strip())
                    if total:
                        bases.setdefault(compact(total[0]).lower(), total[0])
        # Do not extract a convenient prefix from an OCR cell that also holds
        # another column or an unexplained suffix after the total/energy pair.
        if any(_TOTAL_ENERGY_BASIS.search(item['text'])
               and not _TOTAL_ENERGY_BASIS.fullmatch(item['text'].strip()) for item in headers):
            bases = {}
        if any(_TOTAL_ENERGY_BASIS.search(value) for value in bases.values()):
            # Bare column labels such as '100g' and '1회분' also prevent a
            # total/energy header from silently selecting one of two columns.
            if any(not _TOTAL_ENERGY_BASIS.search(item['text'])
                   and not _QUANTITY.search(item['text'])
                   and not _NUTRIENT.search(compact(item['text']))
                   and re.search(r'(?<![\d.])\d+(?:\.\d+)?\s*(?:g|m[lL])(?:\s|$)|1\s*회\s*(?:분|제공량)', item['text'])
                   for item in headers):
                bases = {}
        panels.append(bases)
    return bool(headings), panels[0] if len(panels) == 1 else {}


def _sugar(groups: list[list[dict]]) -> dict:
    candidates = []
    saw_sugar = False
    for lines in groups:
        for line in lines:
            if "당류" not in line["text"] or line["confidence"] < .85:
                continue
            saw_sugar = True
            if any(line.get('partial_' + side) for side in ('left', 'right', 'top', 'bottom')):
                continue
            row = [other for other in lines if other["confidence"] >= .85 and _same_row(line, other)
                   and not any(other.get('partial_' + side) for side in ('left', 'right', 'top', 'bottom'))]
            row = sorted(row, key=lambda item: box(item)[0])
            text = _text(row)
            values = list(_SUGAR.finditer(text))
            if len(values) != 1 or not re.fullmatch(r"\d+(?:\.\d+)?", values[0][1]):
                continue
            match = values[0]
            cell = _NEXT_NUTRIENT.split(text[match.start():], maxsplit=1)[0]
            if len(re.findall(r'\d+(?:\.\d+)?\s*g', cell, re.I)) != 1:
                continue
            _, sy0, _, sy1 = box(line)
            h = max(8, sy1 - sy0)
            has_panels, bases = _panel_bases(line, lines)
            if not has_panels:
                # Minimal text-only labels can have a nearby serving heading,
                # but must not borrow a basis from an unrelated distant column.
                for other in lines:
                    ox0, oy0, ox1, oy1 = box(other)
                    lx0, _, lx1, _ = box(line)
                    if (other["confidence"] < .85 or any(other.get('partial_' + side) for side in ('left', 'right', 'top', 'bottom'))
                            or not -h <= sy0 - oy0 <= h * 12):
                        continue
                    if max(ox0, lx0) > min(ox1, lx1) + h * 6:
                        continue
                    for basis in _BASIS.finditer(other["text"]):
                        bases.setdefault(compact(basis[0]).lower(), basis[0])
            if len(bases) == 1:
                candidates.append((float(match[1]), next(iter(bases.values())), match[0]))
    unique = {(value, compact(basis).lower()) for value, basis, _ in candidates}
    if len(unique) == 1:
        value, basis, quote = candidates[0]
        return {"status": "visible", "value_g": value, "basis": basis, "evidence_text": quote}
    return _sugar_unseen("unreadable" if saw_sugar else "not_visible")


def _multiple_variants(groups: list[list[dict]]) -> bool:
    labels = set()
    for lines in groups:
        for line in lines:
            match = re.fullmatch(r"\s*([^:：]{1,24})\s*[:：]\s*(.+)", line["text"])
            if match and not _GENERIC_FIELD.fullmatch(compact(match[1])) and _formal_materials(match[2]) and _kind(match[2], [line], lines):
                labels.add(compact(match[1]))
    return len(labels) > 1


def extract_ocr_observation(ocr: dict) -> ProductObservation:
    """Build grounded candidates from the supplied OCR dict without extra OCR.

    The caller controls the common OCR pass and wall-clock budget. Missing facts
    remain missing; even explicit exclusion wording does not establish safety.
    """
    groups = _groups(ocr)
    name, quantity, conflict = _named_fields(groups)
    ingredients, mentions = _ingredient_candidates(groups)
    declarations, found_region = _declarations(groups)
    sugar = _sugar(groups)
    variants = _multiple_variants(groups)
    if variants or conflict:
        # The common verifier may recover only facts shared by explicit variants.
        # Do not merge separate ingredient paragraphs or retain a selected SKU.
        declarations = []
        mentions = []
        ingredients = _unseen()
        name = _unseen()
        sugar = _sugar_unseen("unreadable" if sugar["status"] == "visible" else sugar["status"])
    return ProductObservation(
        product_name=name,
        net_quantity=quantity,
        ingredients=ingredients,
        allergen_label_status="partly_readable" if found_region else "not_visible",
        allergen_declarations=declarations,
        ingredient_mentions=mentions,
        sugar=sugar,
        needs_additional_image=True,
        requested_region="제품명과 원재료·알레르기 표시, 영양성분표의 당류와 기준량",
        variant_ambiguous=variants,
        identity_conflict=conflict,
        ambiguity_note="서로 다른 상품명·용량 또는 맛별 표시가 함께 확인됩니다." if variants or conflict else None,
    )
