"""검증한 표시와 판정으로 음성 안내를 만든다."""
from .nutrition import compare_sugar, comparison_sentence

_FRONT_CAPTURE = '상품 앞면을 카메라로 돌려 주세요. 제품명과 맛, g 또는 mL로 적힌 용량이 함께 보이도록 잡고 잠시 고정해 주세요.'
_LABEL_CAPTURE = '상품을 돌려 뒷면이나 옆면의 작은 글씨를 비춰 주세요. 원재료명과 알레르기 표시가 잘리지 않게 가까이 대고 잠시 멈춰 주세요.'
_NUTRITION_CAPTURE = '영양성분표를 카메라로 돌려 주세요. 당류가 적힌 줄과 총내용량 또는 1회 제공량이 적힌 표 윗부분을 함께 보여 주세요.'


def topic(text):
    last=text[-1:]
    return text+('은' if last and '가'<=last<='힣' and (ord(last)-0xac00)%28 else '는')


def next_capture_instruction(result, profile, second_attempt=False):
    """미확인 항목에 맞춰 촬영 동작을 안내한다. 버튼 위치는 각 화면에서 안내한다."""
    if not result.get('needs_additional_image'):
        return None
    if second_attempt:
        return '추가 사진까지 확인했어요. 남은 확인 항목은 제조사에 문의해 주세요.'
    requested = result.get('requested_region') or ''
    if result.get('variant_ambiguous') or result.get('source_conflict'):
        return _FRONT_CAPTURE
    missing_allergen = any(item.get('decision') in {'UNKNOWN', 'NOT_DECLARED_IN_READ_LABEL'}
                           for item in result.get('allergen_results', []))
    missing_avoid = any(item.get('decision') != 'FOUND' for item in result.get('avoid_results', []))
    if missing_allergen or missing_avoid or '원재료' in requested or '알레르기' in requested:
        return _LABEL_CAPTURE
    if '영양' in requested or (profile.sugar_limit_g_per_100g is not None and not result.get('sugar')):
        return _NUTRITION_CAPTURE
    if any(word in requested for word in ['제품명', '상품명', '맛', '용량']) or not result.get('product_name'):
        return _FRONT_CAPTURE
    return _LABEL_CAPTURE


def capture_copy(result):
    candidates=result.get('front_candidates',[])
    lookup=result.get('catalog_lookup',{})
    status=lookup.get('status');resolution=lookup.get('resolution')
    guidance=result.get('capture_guidance') or {}
    if candidates:
        resolution='candidates';summary='상품 후보 확인'
        if any(candidate.get('variant_unconfirmed') for candidate in candidates):
            text='상품명으로 후보를 찾았어요. 맛은 아직 확인하지 못했어요. 이름과 맛, 용량이 같은 후보를 선택해 주세요. 맞는 후보가 없으면 상품 앞면을 다시 비춰 주세요.'
        elif guidance.get('missing_fields')==['quantity']:
            text='용량 표시를 아직 읽지 못했어요. g 또는 mL가 적힌 부분을 비추거나, 후보에서 맛과 용량이 같은 상품을 선택해 주세요.'
        else:text='비슷한 상품 후보를 찾았어요. 후보에서 맛과 용량이 같은 상품을 선택해 주세요. 맞는 후보가 없으면 원재료 표시를 비춰 주세요.'
    elif resolution=='catalog_not_found':
        identity=lookup.get('recognized_identity') or {}
        name=identity.get('name','상품명');quantity=identity.get('quantity')
        text=name+(', '+quantity if quantity else '')+'로 읽었어요. 현재 상품 DB에 일치하는 정보가 없어요. 뒷면이나 옆면의 원재료와 알레르기 표시를 가까이 비춰 주세요.'
        summary='DB 일치 정보 없음';result['requested_region']='뒷면의 원재료·알레르기 표시'
        result.update(product_name=identity.get('name'),net_quantity=quantity,
                      source_scope_note='앞면의 제품명·용량을 읽었으나 현재 상품 DB에 일치하는 정보가 없습니다. 원재료·알레르기 정보는 표시를 직접 촬영해 확인합니다.')
    elif status in {'conflict','ambiguous'}:
        resolution='identity_conflict';summary='상품 구분 추가 확인'
        text='제품명이나 맛, 용량이 서로 달라 상품을 하나로 확인하지 못했어요. 상품 앞면이 카메라를 향하도록 돌려 주세요. 제품명과 맛, 용량이 함께 들어오게 한 뒤 잠시 고정해 주세요.'
        result['requested_region']='앞면의 제품명·맛·용량'
    elif status=='stale':
        resolution='catalog_stale';summary='현재 포장 확인 필요'
        text='상품 DB의 정보가 현재 포장과 같은지 확인이 필요해요. 상품을 돌려 뒷면이나 옆면의 원재료·알레르기 표시를 가까이 비춰 주세요.'
    elif status=='unavailable':
        resolution='catalog_unavailable';summary='DB 연결 확인 필요'
        text='상품 DB에 연결하지 못했어요. 다시 시도하거나 뒷면이나 옆면의 원재료와 알레르기 표시를 비춰 주세요.'
    else:
        resolution=resolution if resolution in {'recognition_failed','identity_incomplete'} else 'identity_incomplete'
        summary='글자 인식이 어려워요' if resolution=='recognition_failed' else '제품명·맛·용량 확인 필요'
        text='아직 사진에서 상품 글자를 읽지 못했어요.' if resolution=='recognition_failed' else '글자 일부를 읽었지만 제품명과 맛, 용량을 함께 확인하지 못했어요.'
        text+=' 먼저 상품 앞면이 카메라를 향하도록 돌려 주세요. 글자가 가로로 놓이게 세우고, 조금씩 가까이 가져온 뒤 잠시 멈춰 주세요.'
        result['requested_region']='앞면의 제품명·맛·용량'
    result.update(speech=text,identification_status=resolution,capture_summary=summary,narration_version='service-v8')
    return result


def refine(result, profile, facts):
    if result.get('source_mode') == 'capture_request':
        return capture_copy(result)
    catalog = result.get('source_mode') == 'catalog'
    parts=[];unconfirmed=[]
    name=result.get('product_name');quantity=result.get('net_quantity')
    if name:parts.append(('상품 DB에서 확인한 ' if catalog else '')+name+(', '+quantity if quantity else '')+'입니다.')
    outcomes=result.get('allergen_results',[])
    for kind,phrase in [('CONTAINS','함유 표시가 있습니다.'),('MAY_CONTAIN','혼입 가능성 표시가 있습니다.')]:
        direct=[x['allergen'] for x in outcomes if x['decision']==kind and x.get('source_kind') not in {'ingredient_table','composition_statement','variant_common'}]
        if direct:parts.append(', '.join(direct)+'의 '+phrase)
        common=[x['allergen'] for x in outcomes if x['decision']==kind and x.get('source_kind')=='variant_common']
        if common:parts.append('사진에 나온 모든 맛의 표시에 공통으로 '+', '.join(common)+' '+phrase)
    for item in outcomes:
        if item['decision']!='CONTAINS':continue
        if item.get('source_kind')=='ingredient_table':parts.append(item['allergen']+' 관련 원료인 '+item['ingredient_text']+'의 포함 표시가 있습니다.')
        elif item.get('source_kind')=='composition_statement':parts.append(item['allergen']+' 관련 원료인 '+item['ingredient_text']+f" {item['percent']:g}퍼센트의 구성비 표시가 있습니다.")
    conflicts=[x['allergen'] for x in outcomes if x.get('source_conflict')]
    if conflicts:parts.append(', '.join(conflicts)+'는 DB와 이번 사진의 표시가 다릅니다.')
    previous=result.get('previous_catalog',{}).get('allergen_results',[])
    for kind,phrase in [('CONTAINS','함유 표시가 있었습니다.'),('MAY_CONTAIN','혼입 가능성 표시가 있었습니다.')]:
        names=[x['allergen'] for x in previous if x['decision']==kind and any(y['allergen']==x['allergen'] and y['decision']=='UNKNOWN' for y in outcomes)]
        if names:parts.append('이전 상품 DB에는 '+', '.join(names)+' '+phrase)
    unknown=[x['allergen'] for x in outcomes if x['decision'] in {'UNKNOWN','NOT_DECLARED_IN_READ_LABEL'}]
    if unknown:unconfirmed.append(', '.join(unknown)+' 관련 정보')
    avoid=result.get('avoid_results',[])
    found=[x['ingredient'] for x in avoid if x['decision']=='FOUND']
    missing=[x['ingredient'] for x in avoid if x['decision']!='FOUND']
    if found:parts.append('기피 성분 '+', '.join(found)+'의 표시가 있습니다.')
    if missing:unconfirmed.append('기피 성분 '+', '.join(missing)+'의 포함 여부')
    sugar=result.get('sugar')
    if sugar:
        parts.append(f"당류는 {sugar['basis']} {sugar['value_g']:g}그램입니다.")
        if profile.sugar_limit_g_per_100g is not None:
            if 'sugar_comparison' not in result:
                result['sugar_comparison'] = compare_sugar(sugar, profile.sugar_limit_g_per_100g, result.get('net_quantity'))
            parts.append(comparison_sentence(result['sugar_comparison']))
    elif profile.sugar_limit_g_per_100g is not None:unconfirmed.append('당류 수치와 기준량')
    if result.get('variant_ambiguous'):unconfirmed.append('상품의 정확한 맛')
    if result.get('label_only'):unconfirmed.append('이전 상품과 같은 제품인지 여부')
    if catalog and result.get('needs_additional_image'):unconfirmed.append('현재 포장 표시')
    if not parts:parts.append('이번 사진에서 확인한 표시정보가 없습니다.')
    if not name and catalog:parts[0]='상품 DB 기준으로, '+parts[0]
    elif not name and not catalog:parts[0]='이번 사진 기준으로, '+parts[0]
    if result.get('label_only'):parts.insert(0,'이전 정보를 합치지 않고 이번 사진의 표시만 안내합니다.')
    if result.get('fallback_used') and not catalog:
        result['processing_notice']='AI 연결이 원활하지 않아 이번 사진에서 읽힌 표시로 먼저 확인했어요.'
        parts.append(result['processing_notice'])
    if unconfirmed:parts.append(topic(', '.join(dict.fromkeys(unconfirmed)))+' 확인이 어려우니 주의해 주세요.')
    instruction=next_capture_instruction(result,profile,second_attempt=len(facts)>1)
    if instruction:parts.append(instruction)
    result['next_capture_instruction']=instruction
    result['speech']=' '.join(parts)
    result['narration_version']='service-v8'
    if not catalog:
        # 인식 원문은 참고용으로 보여 주고 판정에는 검증된 근거만 사용한다.
        current = facts[-1]
        result['product_details']={'ingredients':current.get('verified',{}).get('values',{}).get('ingredients'),'scope':'verified_photo'}
        unique = {}
        for line in [*current.get('ocr', {}).get('lines', []), *current.get('ocr', {}).get('detail_lines', []), *current.get('ocr', {}).get('ingredient_lines', []), *current.get('ocr', {}).get('allergen_lines', [])]:
            if line.get('confidence', 0) >= .7 and line.get('text', '').strip():
                unique.setdefault(line['text'], {k: line[k] for k in ('id', 'text', 'confidence')})
        result['label_check'] = {'image_id': current['image_id'], 'ocr_lines': list(unique.values()),
                                 'scope': '이번 사진의 자동 OCR입니다. 오독 가능성이 있으며, 아래 검증 근거와 구분합니다.'}
    return result
