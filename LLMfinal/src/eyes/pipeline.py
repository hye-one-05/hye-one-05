"""Image facts are cached without a profile; personalization happens afterward."""
from .privacy import write_cache
import base64
import hashlib
import json
import threading
import time
import uuid

from .config import LOCAL, MODEL, ROOT,api_generation_enabled,PaidApiDisabledError
from .evidence import check_observation, verify_with_rule_support
from .gemini import generate_observation, GeminiError, response_text
from .imaging import prepare_image
from .identity import identity_view, exact_visual_link
from .ocr import OCR_VERSION, read_image, read_regions, mark_detail_boundaries
from .label_regions import locate_regions, withhold_multiple_products
from .ingredient_rows import read_ingredient_rows, VERSION as INGREDIENT_ROWS_VERSION
from .allergen_rows import read_allergen_rows, VERSION as ALLERGEN_ROWS_VERSION
from .personalization import Profile, describe
from .schemas import ProductObservation
from .observation_parsing import parse_observation, VERSION as PARSING_VERSION
from .cache_policy import CacheMissError
from .analysis_progress import emit
from .config import generation_unavailable_message
from .ocr_rules import extract_ocr_observation, VERSION as OCR_RULES_VERSION

_analysis_lock = threading.Lock()
LIVE_PROVIDER_TIMEOUT_SECONDS = 20


def local_label_fallback(ocr: dict, image_meta: dict, error: GeminiError, started: float) -> dict:
    """Profile-independent, verified local facts after a transient failure.

    Uses only the already-computed OCR. It never enters the Gemini cache or
    claims that the external model generated this observation. This function
    is called only after the normal Free/allow-generation checks and transport.
    """
    emit('evidence')
    observation = extract_ocr_observation(ocr).model_dump()
    image_id = image_meta['sha256'][:16]
    return {'image_id': image_id, 'image_meta': image_meta, 'observation': observation,
            'ocr': ocr, 'verified': check_observation(observation, ocr, image_id),
            'cache_hit': False, 'model': 'local-ocr-rules', 'model_version': OCR_RULES_VERSION,
            'extraction_method': 'local_ocr_rules_fallback', 'fallback_used': True,
            'fallback_reason': 'provider_unavailable' if error.status_code == 503 else 'network_unavailable',
            'provider_model': MODEL, 'provider_http_status': error.status_code,
            'provider_error_category': error.category,
            'provider_attempts': list(error.attempts), 'usage': None,
            'parsing_version': None, 'parsing_notes': [],
            'latency_seconds': round(time.perf_counter() - started, 3)}


def verify_with_detail(result: dict, image_bytes: bytes, *, allow_region_generation=False) -> dict:
    """Try the small warning panel before the four-tile fallback, at most once."""
    if result.get('region_recovery',{}).get('status')=='multiple_products':
        result['verified']=withhold_multiple_products(result['verified'])
        return result
    size = result.get('image_meta', {}).get('size')
    if result['ocr'].get('detail_lines') and size:
        result['ocr'] = {**result['ocr'], 'detail_lines': mark_detail_boundaries(result['ocr']['detail_lines'], size)}
    emit('evidence');verified=verify_with_rule_support(result['observation'],result['ocr'],result['image_id'])
    confirmed={(a['allergen'],a['kind']) for a in verified['allergens']}
    ingredient_needed=result['ocr'].get('engine')!='disabled' and any(x['field']=='allergen' and x['status']=='UNSUPPORTED'
            and x.get('support_method')=='ingredient_table_component' and (x['value'],x.get('kind')) not in confirmed for x in verified['evidence'])
    if ingredient_needed and result['ocr'].get('ingredient_rows_version')!=INGREDIENT_ROWS_VERSION:
        rows=read_ingredient_rows(image_bytes,result['ocr']['lines'])
        result['ocr']={**result['ocr'],'ingredient_lines':rows['lines'],'ingredient_rows_version':INGREDIENT_ROWS_VERSION,
                       'ingredient_rows_latency_seconds':rows['latency_seconds']}
        verified=verify_with_rule_support(result['observation'],result['ocr'],result['image_id'])
        confirmed={(a['allergen'],a['kind']) for a in verified['allergens']}
    warning_needed=result['ocr'].get('engine')!='disabled' and any(x['field']=='allergen' and x.get('kind')=='MAY_CONTAIN'
            and x['status']=='UNSUPPORTED' and (x['value'],x.get('kind')) not in confirmed for x in verified['evidence'])
    if warning_needed and result['ocr'].get('allergen_rows_version')!=ALLERGEN_ROWS_VERSION:
        rows=read_allergen_rows(image_bytes,result['ocr']['lines'])
        result['ocr']={**result['ocr'],'allergen_lines':rows['lines'],'allergen_rows_version':ALLERGEN_ROWS_VERSION,
                       'allergen_rows_latency_seconds':rows['latency_seconds']}
        verified=verify_with_rule_support(result['observation'],result['ocr'],result['image_id'])
    confirmed={(a['allergen'],a['kind']) for a in verified['allergens']}
    needed=result['ocr'].get('engine')!='disabled' and any(x['field'] in {'allergen','sugar'} and x['status']=='UNSUPPORTED'
            and ((x['value'],x.get('kind')) not in confirmed if x['field']=='allergen' else verified['sugar'] is None) for x in verified['evidence'])
    if needed and 'detail_lines' not in result['ocr']:
        detail=read_image(image_bytes,detailed=True)
        result['ocr']={**result['ocr'],'detail_lines':detail['lines'],'detail_engine':detail['engine'],
                       'detail_latency_seconds':detail['latency_seconds']}
        verified=verify_with_rule_support(result['observation'],result['ocr'],result['image_id'])
    confirmed={(a['allergen'],a['kind']) for a in verified['allergens']}
    missing={x['field'] for x in verified['evidence'] if x['field'] in {'allergen','sugar'} and x['status']=='UNSUPPORTED'
             and ((x['value'],x.get('kind')) not in confirmed if x['field']=='allergen' else verified['sugar'] is None)}
    blocked=any(result['observation'].get(flag) or verified.get(flag) for flag in ('variant_ambiguous','identity_conflict'))
    if missing and result['ocr'].get('engine')!='disabled' and not blocked and not result.get('fallback_used') and 'region_recovery' not in result:
        try:
            emit('detail')
            region=locate_regions(image_bytes,result['ocr'],allow_generation=allow_region_generation)
            result['region_recovery']={'status':'complete','plan':region['plan'],'model':region['model'],
                                       'cache_hit':region['cache_hit'],'physical_calls':region['physical_calls']}
            if region['plan']['multiple_products']:
                result['region_recovery']['status']='multiple_products'
                verified=withhold_multiple_products(verified)
            else:
                wanted={'nutrition' if field=='sugar' else 'allergen' for field in missing}
                regions=[x for x in region['plan']['regions'] if x['kind'] in wanted]
                crop=read_regions(image_bytes,regions)
                complete=[x for x in crop['lines'] if not any(x.get('partial_'+side) for side in ('left','right','top','bottom'))]
                result['ocr']={**result['ocr'],'detail_lines':[*result['ocr'].get('detail_lines',[]),*complete]}
                result['region_recovery']['ocr']=crop
                verified=verify_with_rule_support(result['observation'],result['ocr'],result['image_id'])
        except CacheMissError:
            result['region_recovery']={'status':'not_cached','physical_calls':0}
        except GeminiError as error:
            if error.status_code!=503 and error.category!='network':raise
            result['region_recovery']={'status':'provider_unavailable','http_status':error.status_code,'physical_calls':1}
        except (ValueError,OSError,TimeoutError):
            result['region_recovery']={'status':'unreadable_region'}
    result['verified']=verified
    return result


def extract_image(data: bytes, use_ocr: bool = True, *, allow_generation: bool = True) -> dict:
    image_bytes, image_meta = prepare_image(data)
    prompt = (ROOT / 'prompts/extract_product_v2.txt').read_text(encoding='utf-8')
    schema = ProductObservation.model_json_schema()
    fingerprint = json.dumps({'model': MODEL, 'prompt': prompt, 'schema': schema, 'ocr': OCR_VERSION if use_ocr else None}, sort_keys=True).encode()
    cache_key = hashlib.sha256(image_bytes + fingerprint).hexdigest()
    cache_dir = LOCAL / 'cache/extractions'
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f'{cache_key}.json'
    started = time.perf_counter()
    emit('waiting')
    with _analysis_lock:
        if cache_file.exists():
            emit('cache')
            result = json.loads(cache_file.read_text(encoding='utf-8'))
            reprocessed = result.get('parsing_version') != PARSING_VERSION
            if reprocessed:
                observation, notes = parse_observation(json.dumps(result['observation'], ensure_ascii=False))
                result = {**result, 'observation': observation, 'parsing_version': PARSING_VERSION,
                          'parsing_notes': [*result.get('parsing_notes', []), *notes],
                          'observation_reprocessed': True}
            result=verify_with_detail(result,image_bytes,allow_region_generation=allow_generation)
            recovery=result.get('region_recovery',{})
            reused=not recovery.get('physical_calls') and recovery.get('status')!='unreadable_region'
            return {**result, 'cache_hit': reused, 'request_latency_seconds': round(time.perf_counter() - started, 3)}
        if not allow_generation:raise CacheMissError('동일 이미지·모델·추출 설정의 저장 응답이 없습니다.')
        if not api_generation_enabled():
            raise PaidApiDisabledError(generation_unavailable_message())
        emit('ocr');ocr = read_image(image_bytes) if use_ocr else {'engine': 'disabled', 'lines': [], 'latency_seconds': 0}
        hint = '\n'.join(f"{line['id']}: {line['text']}" for line in ocr['lines'])
        emit('model')
        try:
            # This is a socket I/O timeout, not an end-to-end latency promise.
            # The shared client keeps its historical defaults for experiments;
            # the live service performs one attempt before verified local help.
            response = generate_observation(MODEL, base64.b64encode(image_bytes).decode('ascii'), prompt, schema, hint,
                                            max_attempts=1, timeout_seconds=LIVE_PROVIDER_TIMEOUT_SECONDS)
        except GeminiError as error:
            if use_ocr and ocr.get('engine') != 'disabled' and (error.status_code == 503 or error.category == 'network'):
                return local_label_fallback(ocr, image_meta, error, started)
            raise
        try:
            observation,parsing_notes=parse_observation(response_text(response))
        except (ValueError,TypeError):
            failure_dir=LOCAL/'cache/failed_responses';failure_dir.mkdir(parents=True,exist_ok=True)
            write_cache((failure_dir/f'{cache_key}_{uuid.uuid4().hex}.json'),json.dumps({'raw_response':response,'parsing_version':PARSING_VERSION},ensure_ascii=False,indent=2))
            raise ValueError('모델 응답 형식을 확인하지 못했습니다. 표시사항이 선명한 사진으로 다시 확인해 주세요.') from None
        image_id = image_meta['sha256'][:16]
        result = {'image_id': image_id, 'image_meta': image_meta, 'observation': observation,
                  'ocr': ocr, 'verified': check_observation(observation, ocr, image_id),
                  'cache_hit': False, 'model': MODEL, 'model_version': response.get('modelVersion'),
                  'usage': response.get('usageMetadata'), 'raw_response': response,
                  'provider_attempts':response.get('_eyes_request_attempts',[]),
                  'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest(),
                  'schema_sha256': hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest(),
                  'parsing_version':PARSING_VERSION,'parsing_notes':parsing_notes,
                  'latency_seconds': round(time.perf_counter() - started, 3)}
        write_cache(cache_file,json.dumps(result, ensure_ascii=False, indent=2))
        result=verify_with_detail(result,image_bytes,allow_region_generation=allow_generation)
        result['latency_seconds']=round(time.perf_counter()-started,3)
        return result


def describe_facts(facts: list[dict], profile: Profile) -> dict:
    link = None
    if len(facts) == 2 and all(item.get('identity_view') for item in facts):
        link = exact_visual_link(facts[0]['identity_view'], facts[1]['identity_view'],
                                 [item['image_id'] for item in facts])
    result = describe([item['verified'] for item in facts], profile, second_attempt=len(facts) == 2, visual_link=link)
    current = facts[-1]
    result.update(model=current.get('model', MODEL),
                  models_used=list(dict.fromkeys(item.get('model', MODEL) for item in facts)),
                  extraction_method=current.get('extraction_method', 'vlm_ocr'),
                  fallback_used=bool(current.get('fallback_used')),
                  fallback_reason=current.get('fallback_reason'),
                  provider_attempts=current.get('provider_attempts', []))
    if current.get('fallback_used'):
        result['source_scope_note'] = '마지막 사진은 외부 AI 연결이 어려워 로컬 OCR과 규칙으로 대조했습니다. 읽힌 근거가 없는 항목은 확인하지 못한 상태입니다.'
    return result


def analyze(data: bytes, profile: Profile, previous: list[dict] | None = None) -> tuple[dict, list[dict]]:
    if previous and len(previous) >= 2:
        raise ValueError('한 번의 분석에는 최대 두 장까지 사용할 수 있습니다. 새 분석을 시작해 주세요.')
    if previous:
        _, metadata = prepare_image(data)
        if any(item.get('image_id') == metadata['sha256'][:16] for item in previous):
            raise ValueError('이미 확인한 사진입니다. 표시사항의 다른 부분이 보이는 사진을 추가해 주세요.')
    current = extract_image(data)
    # Private in-memory session field: never returned in the public JSON or
    # written into the profile-independent extraction cache.
    current['identity_view'] = identity_view(data)
    facts = list(previous or []) + [current]
    if len(facts) > 2:
        raise ValueError('한 번의 분석에는 최대 두 장까지 사용할 수 있습니다. 새 분석을 시작해 주세요.')
    result = describe_facts(facts, profile)
    result.update(analysis_id=uuid.uuid4().hex, cache_hit=current['cache_hit'],
                  model=current.get('model', MODEL), source_scope_note=result.get('source_scope_note') or '사진과 OCR에서 대조한 표시정보입니다. 보이지 않는 성분은 확인하지 못한 상태입니다.',
                  latency_seconds=current.get('request_latency_seconds', current['latency_seconds']),
                  images=[{'image_id': item['image_id'], 'size': item['image_meta']['size'], 'ocr_lines': len(item['ocr']['lines'])} for item in facts])
    return result, facts

