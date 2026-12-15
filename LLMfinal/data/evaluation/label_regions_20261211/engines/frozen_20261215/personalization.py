from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .evidence import canonical_allergen, normalize
from .nutrition import compare_sugar, comparison_sentence


class Profile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    allergens: list[str] = Field(default_factory=list, max_length=10)
    avoid_ingredients: list[str] = Field(default_factory=list, max_length=5)
    sugar_limit_g_per_100g: float | None = Field(default=None, ge=0, le=100)
    explanation_length: Literal['standard', 'short'] = 'standard'


def product_link(first: dict, second: dict, visual_link: dict | None = None) -> dict:
    if first.get('variant_ambiguous') or second.get('variant_ambiguous'):
        return {'matched': False, 'reason': 'variant_ambiguous'}
    if first.get('identity_conflict') or second.get('identity_conflict'):
        return {'matched': False, 'reason': 'identity_conflict'}
    a = normalize(first['values'].get('product_name') or '')
    b = normalize(second['values'].get('product_name') or '')
    generic_names={'오리온','닥터유','dryou','orion','wpi','pro'}
    if a in generic_names:a=''
    if b in generic_names:b=''
    qa = normalize(first['values'].get('net_quantity') or '')
    qb = normalize(second['values'].get('net_quantity') or '')
    if qa and qb and qa != qb:
        return {'matched': False, 'reason': 'quantity_conflict'}
    if a and b:
        matched = a == b
        return {'matched': matched, 'reason': 'supported_names' if matched else 'name_conflict'}
    if (visual_link and visual_link.get('method') == 'exact_pixel_containment_v1'
            and all(item.get('image_id') for item in (first, second))
            and visual_link.get('image_ids') == [first['image_id'], second['image_id']]):
        return {'matched': True, 'reason': 'exact_visual_overlap', 'visual_evidence': visual_link}
    return {'matched': False, 'reason': 'name_not_supported'}


def same_product(first: dict, second: dict, visual_link: dict | None = None) -> bool:
    return product_link(first, second, visual_link)['matched']


def describe(verified: list[dict], profile: Profile, second_attempt: bool = False, visual_link: dict | None = None) -> dict:
    link = product_link(*verified, visual_link) if len(verified) == 2 else None
    if link and not link['matched']:
        return {'product_name': None, 'allergen_results': [], 'evidence': [], 'sugar': None,
                'needs_additional_image': True, 'merge_blocked': True, 'priority': 'unknown',
                'image_link': link,
                'speech': '두 사진이 같은 상품인지 확인하지 못해 정보를 합치지 않았습니다. 새 분석에서 상품명과 표시사항이 보이는 사진을 올려 주세요.',
                'requested_region': '같은 상품의 제품명과 원재료·알레르기 표시'}
    evidence = [entry for item in verified for entry in item['evidence']]
    confirmed = [entry for item in verified for entry in item['allergens']]
    name = next((item['values']['product_name'] for item in reversed(verified) if item['values'].get('product_name')), None)
    quantity = next((item['values']['net_quantity'] for item in reversed(verified) if item['values'].get('net_quantity')), None)
    sugar_item = next((item for item in reversed(verified) if item['sugar']), None)
    sugar = sugar_item['sugar'] if sugar_item else None
    sugar_comparison = compare_sugar(sugar, profile.sugar_limit_g_per_100g,
                                    sugar_item['values'].get('net_quantity') if sugar_item else None)
    sentences = []
    if any(item.get('variant_ambiguous') for item in verified):
        sentences.append('서로 다른 맛의 표시가 함께 있어 현재 상품의 맛을 하나로 확인하지 못했습니다.')
    if any(item.get('identity_conflict') for item in verified):
        sentences.append('사진 안의 상품명이나 용량 표시가 서로 달라 재확인이 필요합니다.')
    outcomes = []
    for allergen in profile.allergens:
        allergen = canonical_allergen(allergen)
        kinds = {item['kind'] for item in confirmed if item['allergen'] == allergen}
        decision = 'CONTAINS' if 'CONTAINS' in kinds else ('MAY_CONTAIN' if 'MAY_CONTAIN' in kinds else 'UNKNOWN')
        outcome={'allergen':allergen,'decision':decision}
        support=next((item for item in confirmed if item['allergen']==allergen and item['kind']==decision),None)
        if support and support.get('source_kind'):outcome.update({k:support.get(k) for k in ['source_kind','ingredient_text','percent','variant_labels']})
        outcomes.append(outcome)
    # Confirmed relevant facts come before uncertainty, then preferences and name.
    outcomes.sort(key=lambda item: {'CONTAINS': 0, 'MAY_CONTAIN': 1, 'UNKNOWN': 2}[item['decision']])
    for outcome in outcomes:
        allergen, decision = outcome['allergen'], outcome['decision']
        if decision == 'CONTAINS':
            if outcome.get('source_kind')=='composition_statement':
                sentences.append(f"등록하신 {allergen} 관련 원료는 {outcome['ingredient_text']}이며, 원료 구성에 {outcome['percent']:g}퍼센트 포함된다고 표시됩니다.")
            elif outcome.get('source_kind')=='ingredient_table':
                sentences.append(f"등록하신 {allergen} 관련 원재료는 {outcome['ingredient_text']}이며, 원재료명에 포함되어 있습니다.")
            elif outcome.get('source_kind')=='variant_common':sentences.append(f'사진에 함께 나온 모든 맛의 표시에서 {allergen} 함유가 공통으로 확인됩니다.')
            elif outcome.get('source_kind')=='catalog':sentences.append(f'상품 DB에는 등록하신 {allergen}의 함유 표시가 있습니다.')
            else:sentences.append(f'등록하신 {allergen}의 함유 표시가 확인됩니다.')
        elif decision == 'MAY_CONTAIN':
            sentences.append(f'사진에 함께 나온 모든 맛의 표시에서 {allergen} 혼입 가능성이 공통으로 확인됩니다.' if outcome.get('source_kind')=='variant_common' else (f'상품 DB에는 등록하신 {allergen}의 혼입 가능성 주의문구가 있습니다.' if outcome.get('source_kind')=='catalog' else f'등록하신 {allergen}의 혼입 가능성 주의문구가 확인됩니다.'))
        else:
            sentences.append(f'{allergen} 관련 전체 표시사항을 확인하지 못했습니다.')
    ingredients = next((item['values']['ingredients'] for item in reversed(verified) if item['values'].get('ingredients')), '')
    avoid_results = []
    for avoid in profile.avoid_ingredients:
        if avoid and normalize(avoid) in normalize(ingredients):
            avoid_results.append({'ingredient': avoid, 'decision': 'FOUND'})
            sentences.append(f'기피 성분으로 등록한 {avoid}가 원재료 표시에서 확인됩니다.')
        else:
            avoid_results.append({'ingredient': avoid, 'decision': 'UNKNOWN'})
            sentences.append(f'기피 성분 {avoid}의 포함 여부는 확인되지 않았습니다.')
    if sugar:
        sentences.append(f"당류는 {sugar['basis']} {sugar['value_g']:g}그램으로 표시됩니다.")
        if profile.sugar_limit_g_per_100g is not None:
            sentences.append(comparison_sentence(sugar_comparison))
    elif profile.sugar_limit_g_per_100g is not None:
        sentences.append('당류 수치와 기준량을 확인하지 못했습니다.')
    if name and (profile.explanation_length == 'standard' or not sentences):
        sentences.append(f'상품은 {name}' + (f', {quantity}입니다.' if quantity else '입니다.'))
    elif not name:
        sentences.append('상품명을 확실하게 확인하지 못했습니다.')
    missing_allergen = any(item['decision'] == 'UNKNOWN' for item in outcomes)
    missing_sugar = bool(sugar_comparison and sugar_comparison['decision'] == 'UNKNOWN'
                         and sugar_comparison.get('reason') != 'volume_basis')
    missing_ingredients = bool(profile.avoid_ingredients) and not ingredients
    needs = missing_allergen or missing_sugar or not name or missing_ingredients or any(item.get('identity_conflict') or item.get('variant_ambiguous') for item in verified)
    requested = '제품명과 원재료·알레르기 표시' if missing_allergen or not name else ('원재료 표시' if missing_ingredients else '영양성분표의 당류와 기준량')
    if any(item.get('identity_conflict') or item.get('variant_ambiguous') for item in verified):
        requested = '현재 상품의 맛·용량·제품명과 알레르기 표시'
    if needs:
        sentences.append(f'추가 사진에는 {requested} 부분이 선명하게 보이도록 해 주세요.' if not second_attempt else '추가 사진에서도 필요한 정보를 확인하지 못했습니다. 포장지나 제조사 정보를 직접 확인해 주세요.')
    if not outcomes and profile.sugar_limit_g_per_100g is None and not profile.avoid_ingredients:
        sentences.insert(0, '나에게 필요한 확인 항목을 선택하면 그 정보를 먼저 안내합니다.')
    return {'product_name': name, 'net_quantity': quantity, 'allergen_results': outcomes, 'avoid_results': avoid_results,
            'image_link': link, 'variant_ambiguous':any(x.get('variant_ambiguous') for x in verified),
            'sugar': sugar, 'sugar_comparison': sugar_comparison, 'evidence': evidence, 'needs_additional_image': needs,
            'merge_blocked': False, 'requested_region': requested if needs else None,
            'priority': 'contains' if any(i['decision'] == 'CONTAINS' for i in outcomes) else ('precaution' if any(i['decision'] == 'MAY_CONTAIN' for i in outcomes) else ('unknown' if needs else 'observed')),
            'speech': ' '.join(sentences), 'source_scope': '현재 사진에서 확인한 표시정보 안내이며 섭취 안전성 판정이 아닙니다.'}

