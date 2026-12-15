"""Retake directions from observed identity gaps, never expected food facts."""
from .front_fields import canonical_text,name_components
from .front_lookup import norm,sizes


def capture_guidance(observation,candidates,products):
    ids={c['id'] for c in candidates}
    if not ids:return None
    high=norm(canonical_text(observation['text']))
    named=[p for p in products if p.id in ids and
           (norm(p.name) in high or name_components(p,observation.get('lines',[])))]
    missing=[]
    if not named:missing.append('product_name_or_flavour')
    if not sizes(observation['text']):missing.append('quantity')
    if missing==['quantity']:
        return {'missing_fields':missing,'region':'상품 앞면의 g·mL 용량 표시',
                'instruction':'상품 후보는 찾았지만 용량 글자를 읽지 못해 확정하지 않았어요. 상품을 조금 더 가까이 가져와 g 또는 mL 앞의 숫자가 크게 보이도록 해 주세요.'}
    if missing:
        return {'missing_fields':missing,'region':'상품 앞면의 제품명·맛·g 또는 mL 용량 표시',
                'instruction':'상품 후보는 찾았지만 제품명·맛·용량을 함께 읽지 못해 확정하지 않았어요. 앞면이 화면을 채우도록 가까이 가져오고, 포장지를 펴서 카메라와 평행하게 잠시 멈춰 주세요.'}
    return {'missing_fields':['brand_or_ambiguity'],'region':'상품 앞면의 브랜드와 제품명·맛·용량',
            'instruction':'앞면 글자는 일부 읽혔지만 브랜드나 상품 구분을 확인하지 못했어요. 브랜드와 제품명·맛·용량이 함께 보이도록 포장지를 펴서 다시 비춰 주세요.'}
