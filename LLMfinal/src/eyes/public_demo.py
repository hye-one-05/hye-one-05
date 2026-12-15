"""Explicit, public stored-result examples; never an image recognizer.

Only profile-independent observations from public product labels are bundled.
The original manufacturer images and private runtime caches are not shipped.
"""
from copy import deepcopy
from functools import lru_cache
from html import escape
import hashlib
import importlib.util
import json

from .config import ROOT, LOCAL
from .evidence import check_observation
from .personalization import describe as personalize
from .schemas import ProductObservation
from . import product_db
from .narration import refine

IDS = ('replay-l002', 'replay-s001', 'replay-nacho-db')
FOLDER = ROOT / 'data/public_demo'
NOTICE = '저장 분석 재생입니다. 과거 저장 관측을 현재 확인 항목과 대조하며, 새 사진의 OCR 또는 AI 분석 결과가 아닙니다. 설명 카드는 실제 상품 사진이 아닙니다.'


def is_sample(sample_id):
    return sample_id in IDS


@lru_cache(maxsize=3)
def _stored(sample_id):
    if not is_sample(sample_id):
        raise ValueError('등록된 저장 예시를 선택해 주세요.')
    row = json.loads((FOLDER / (sample_id + '.json')).read_text(encoding='utf-8'))
    if row['id'] != sample_id:
        raise ValueError('저장 예시의 식별자가 일치하지 않습니다.')
    if row['kind'] == 'label_snapshot':
        ProductObservation.model_validate(row['observation'])
    elif row['kind'] == 'catalog_selection':
        product_db.Product.model_validate(row['product'])
    else:
        raise ValueError('지원하지 않는 저장 예시입니다.')
    return row


def samples():
    result = []
    for sid in IDS:
        if not (FOLDER / (sid + '.json')).is_file():
            continue
        row = _stored(sid)
        prefix = '저장 분석 재생 · DB 직접 선택' if row['kind'] == 'catalog_selection' else '저장 분석 재생'
        result.append({'id': sid, 'name': prefix + ' · ' + row['name'],
                       'source_type': row['source_type'], 'source_url': row['source_url'],
                       'default_view': 'full', 'replay_mode': True})
    return result


def ocr_status():
    from .runtime import missing_ocr_assets
    missing = []
    for name in ('paddle', 'paddleocr', 'numpy', 'cv2'):
        try:
            if importlib.util.find_spec(name) is None:
                missing.append(name)
        except (ImportError, ValueError):
            missing.append(name)
    assets = missing_ocr_assets(LOCAL)
    return {'ready': not missing and not assets, 'missing_modules': missing,
            'missing_models': assets, 'downloads_performed': False}


def card(sample_id):
    """An original text illustration, deliberately distinct from a photo."""
    row = _stored(sample_id)
    lines = ['저장 분석 재생 · 설명 카드', row['name'], '실제 상품 사진이 아닙니다.',
             '저장된 표시 문구로 개인화와 음성 안내를 체험합니다.']
    if row['kind'] == 'label_snapshot':
        obs = row['observation']
        declarations = obs.get('allergen_declarations', [])
        if declarations:
            lines.append('표시 예: ' + declarations[0]['evidence_text'][:60])
        sugar = obs.get('sugar', {})
        lines.append('당류: ' + (f"{sugar['basis']} {sugar['value_g']:g}g" if sugar.get('value_g') is not None else '수치와 기준량 미확인'))
    else:
        lines += ['사용자가 이 상품의 DB 예시를 직접 선택한 경우입니다.', '자동 카메라 식별 성공을 뜻하지 않습니다.']
    lines += ['원본 이미지와 최신 표시는 아래 출처에서 확인해 주세요.', row['source_url']]
    text = ''.join(f'<text x="64" y="{115+i*66}" font-size="{36 if i==0 else 27}">{escape(line)}</text>' for i, line in enumerate(lines))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="760" viewBox="0 0 1200 760" role="img" aria-label="실제 사진이 아닌 저장 예시 설명 카드">'
            '<rect width="1200" height="760" fill="#fffdf5"/><rect x="32" y="32" width="1136" height="696" rx="24" fill="white" stroke="#e4c95f" stroke-width="3"/>'
            '<g font-family="sans-serif" fill="#262626">' + text + '</g></svg>').encode('utf-8')


def fact(sample_id):
    row = deepcopy(_stored(sample_id))
    if row['kind'] == 'label_snapshot':
        result = {k: row[k] for k in ('image_id', 'image_meta', 'observation', 'ocr', 'model', 'model_version')}
        result['verified'] = check_observation(result['observation'], result['ocr'], result['image_id'])
        result.update(catalog_record=None, catalog_lookup={'status': 'not_found', 'product': None, 'candidates': []})
    else:
        digest = hashlib.sha256(card(sample_id)).hexdigest()
        result = {'image_id': digest[:16], 'image_meta': {'sha256': digest, 'size': [1200, 760]},
                  'ocr': {'engine': 'stored-catalog-selection', 'lines': []},
                  'verified': product_db.verified_product(row['product']),
                  'catalog_record': row['product'],
                  'catalog_lookup': {'status': 'matched', 'product': row['product'], 'candidates': [],
                                     'method': 'user_selected_stored_db_example'},
                  'model': 'local-catalog'}
    result.update(public_demo_id=sample_id, replay_mode=True, identity_view=None, cache_hit=True)
    return result


def is_replay(facts):
    return bool(facts) and all(is_sample(item.get('public_demo_id')) for item in facts)


def preview_images(facts):
    return [{'image_id': 'replay-card-' + item['public_demo_id'], 'size': [1200, 760],
             'replay_preview': True} for item in facts]


def mark_result(result, facts):
    if not is_replay(facts):
        return result
    result = deepcopy(result)
    row = _stored(facts[-1]['public_demo_id'])
    note = NOTICE
    if row['kind'] == 'catalog_selection':
        note += ' 사용자가 직접 고른 DB 예시이며 자동 카메라 식별 결과가 아닙니다.'
    if result.get('catalog_snapshot_stale'):
        note += ' 조회한 지 오래된 DB 자료여서 함유 판정은 보류합니다. 현재 표시를 확인해 주세요.'
    source_mode = result.get('source_mode', 'label')
    result.update(replay_mode=True, replay_sample_id=row['id'],
                  execution_mode='stored_result_replay', new_ocr_inference=False, new_model_inference=False,
                  source_mode='stored_replay', replay_source_mode=source_mode,
                  replay_original_model=facts[-1].get('model'), model='stored-result-replay',
                  models_used=['stored-result-replay'],
                  sample_source={'type': row['source_type'], 'url': row['source_url'], 'note': note},
                  source_scope_note=note,
                  replay_note=note)
    result['speech'] = note + ' ' + result['speech'].replace('이번 사진', '저장 관측').replace('현재 사진', '저장 관측')
    for entry in result.get('evidence', []):
        entry.update(evidence_origin='stored_catalog' if source_mode == 'catalog' else 'stored_ocr',
                     image_id=None, lines=[])
    if result.get('product_details'):
        result['product_details']['scope'] = 'stored_catalog' if source_mode == 'catalog' else 'stored_label'
    if result.get('label_check'):
        result['label_check']['image_id'] = None
        result['label_check']['scope'] = '저장된 OCR 문구입니다. 새 사진을 읽은 결과가 아니며 독립적인 사람 정답과 구분합니다.'
    return result


def describe(facts, profile):
    if not is_replay(facts) or len(facts) != 1:
        raise ValueError('저장 예시는 한 상품씩 재생합니다. 새 사진과 합치지 않습니다.')
    current = facts[0]
    row = _stored(current['public_demo_id'])
    if row['kind'] == 'label_snapshot':
        from .shopping import describe_facts
        result = describe_facts(facts, profile)
    else:
        result = product_db.describe_catalog(current['catalog_record'], profile)
        if result is None:
            # Do not bypass the production catalog's 90-day freshness rule.
            blank = {'values': {'product_name': row['product']['name'], 'net_quantity': row['product']['quantity']},
                     'allergens': [], 'sugar': None, 'evidence': []}
            result = personalize([blank], profile)
            result.update(source_mode='catalog', needs_additional_image=True,
                          requested_region='현재 포장의 원재료·알레르기 표시', catalog_snapshot_stale=True,
                          source_scope_note='조회한 지 오래되었거나 검토되지 않은 DB 자료이므로 함유 판정을 재생하지 않습니다. 현재 표시를 확인해 주세요.')
        result['catalog_lookup'] = product_db.public_lookup(current['catalog_lookup'])
        result = refine(result, profile, facts)
    return mark_result(result, facts)


def replay(sample_id, profile):
    facts = [fact(sample_id)]
    return describe(facts, profile), facts, card(sample_id)
