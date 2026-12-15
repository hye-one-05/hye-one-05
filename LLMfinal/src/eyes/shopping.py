"""Service routing: local catalog first, label extraction as the fallback.

The original image-only research pipeline remains unchanged.
"""
import time,uuid,copy
from .imaging import prepare_image
from .identity import identity_view,exact_visual_link
from .ocr import read_image,read_front_image,read_front_brand_region
from .front_latin import read_front_quantities,early_quantity_eligible
from . import pipeline,product_db
from .narration import refine
from .analysis_progress import emit
from . import front_vision
from .budget import BudgetError
from .cache_policy import CacheMissError
from .config import PaidApiDisabledError
from .gemini import GeminiError
from .credentials import CredentialError


def decode_barcodes(data):
    try:
        import cv2,numpy as np
        pixels=cv2.imdecode(np.frombuffer(data,dtype=np.uint8),cv2.IMREAD_COLOR)
        found,values,_,_=cv2.barcode_BarcodeDetector().detectAndDecodeWithType(pixels)
        return [x for x in values if product_db.valid_gtin(x)] if found else []
    except ImportError:return []
    except (AttributeError,cv2.error):return []


def label_visible(ocr):
    text=product_db.normalized(' '.join(x['text'] for x in ocr.get('lines',[]) if x.get('confidence',0)>=.7))
    strong=any(x in text for x in ['원재료','알레르기','알러지','영양성분','영양정보','제조시설','ingredients','nutritionfacts','allergens','contains'])
    # Front marketing such as 국산 검은콩 함유 is not an ingredient panel.
    import re
    allergy_statement=bool(re.search('(?:'+'|'.join(product_db.ALLERGENS)+')(?:함유|포함)',text))
    return strong or allergy_statement


def empty_fact(data,meta,ocr,observation,match):
    return {'image_id':meta['sha256'][:16],'image_meta':meta,'ocr':ocr,'cache_hit':True,
            'verified':{'image_id':meta['sha256'][:16],'values':{},'allergens':[],'sugar':None,'evidence':[]},
            'identity_view':identity_view(data),'identity_observation':observation,'catalog_lookup':match,
            'catalog_record':match['product'],'is_capture_request':False}


def visual_front_candidates(data, ocr, match, products, *, allow_generation):
    """Supplement unresolved front candidates without changing OCR or food facts."""
    if (not front_vision.enabled_for_request() or match.get('product') or not products
            or match.get('status') in {'unavailable', 'conflict', 'stale'}
            or match.get('resolution') == 'catalog_not_found' or label_visible(ocr)
            or ocr.get('empty_image') or len(match.get('front_candidates', [])) == 1):
        return match, None
    emit('model')
    try:
        fact = front_vision.extract_front(data, allow_generation=allow_generation)
        suggestions = front_vision.suggest_front(fact['observation'], products)
    except CacheMissError:
        return match, {'status': 'not_cached'}
    except (PaidApiDisabledError, BudgetError, CredentialError) as error:
        return match, {'status': 'unavailable', 'reason': type(error).__name__}
    except (GeminiError, ValueError, OSError, TimeoutError) as error:
        return match, {'status': 'unavailable', 'reason': type(error).__name__,
                       'http_status': getattr(error, 'status_code', None)}
    info = {k: fact.get(k) for k in ('model', 'cache_hit', 'physical_calls', 'latency_seconds')}
    info.update(status='complete', requires_user_confirmation=True)
    observed = fact['observation']
    review_reason = ('multiple_products' if observed.get('multiple_products') else
                     'foreign_market' if observed.get('foreign_market') else
                     'not_food_package' if observed.get('package_type') == 'not_food_package' else None)
    if review_reason:
        updated = copy.deepcopy(match)
        updated.update(status='identity_incomplete', product=None, front_candidates=[],
                       front_vision_review_required=True, front_review_reason=review_reason,
                       resolution='visual_review_required')
        updated.pop('capture_guidance', None)
        info['review_reason'] = review_reason
        return updated, info
    if not suggestions:
        return match, info
    updated = copy.deepcopy(match)
    candidates = {item['id']: item for item in suggestions}
    for item in match.get('front_candidates', []):
        candidates.setdefault(item['id'], item)
    updated['front_candidates'] = list(candidates.values())[:5]
    updated['resolution'] = 'vlm_candidates'
    updated['front_vision_suggestions'] = True
    return updated, info


def capture_request(fact,profile):
    match=fact['catalog_lookup'];reasons={'not_found':'등록된 상품 DB에서 정확한 제품을 찾지 못했습니다.',
        'identity_incomplete':'상품명·제조사·맛·용량을 함께 확인하지 못했습니다.',
        'ambiguous':'여러 상품이 후보여서 하나로 확인하지 못했습니다.',
        'conflict':'사진의 상품명이나 맛·용량이 서로 달라 상품 정보를 연결하지 않았습니다.',
        'stale':'상품 DB의 확인 시점이 오래되어 현재 표시를 다시 확인해야 합니다.',
        'unavailable':'상품 DB를 읽지 못해 현재 표시를 확인해야 합니다.'}
    candidates=match.get('front_candidates',[])
    result={'product_name':None,'net_quantity':None,'allergen_results':[{'allergen':a,'decision':'UNKNOWN'} for a in profile.allergens],
        'evidence':[],'sugar':None,'needs_additional_image':True,'merge_blocked':False,'priority':'unknown',
        'speech':reasons.get(match['status'],'상품을 확실하게 확인하지 못했습니다.')+' 상품의 제품명·맛·용량과 원재료·알레르기 표시 부분을 카메라에 보여 주세요.',
        'requested_region':'현재 상품의 제품명·맛·용량과 원재료·알레르기 표시',
        'source_mode':'capture_request','source_scope_note':'이 단계에서는 상품을 확정하지 않았으며 원재료나 알레르기 성분의 부재를 판단하지 않습니다.',
        'catalog_lookup':product_db.public_lookup(match)}
    if candidates:
        choices='; '.join(f"{i+1}번 {c['name']} {c['quantity']}" for i,c in enumerate(candidates))
        result.update(front_candidates=candidates,speech='상품 후보를 찾았습니다. '+choices+'. 상품 후보 확인을 눌러 제품명과 용량이 맞는 상품을 선택해 주세요. 목록에 없으면 원재료 표시를 보여 주세요.',requested_region='후보의 제품명·맛·용량 확인 또는 현재 상품의 원재료·알레르기 표시')
        guidance=match.get('capture_guidance')
        if guidance:
            result.update(capture_guidance=guidance,requested_region=guidance['region'],
                          speech=guidance['instruction']+' 상품 후보 확인에서 이름과 용량을 직접 확인하거나, 원재료·알레르기 표시를 보여 주셔도 돼요.')
    return result


def confirm_front(facts,product_id,profile):
    """User explicitly confirms one of the server-held OCR suggestions."""
    if len(facts)!=1 or not facts[0].get('is_capture_request'):raise ValueError('앞면 후보를 확인할 수 있는 분석이 아닙니다. 새로 촬영해 주세요.')
    first=facts[0];allowed={x['id'] for x in first.get('catalog_lookup',{}).get('front_candidates',[])}
    if product_id not in allowed:raise ValueError('이 사진에서 찾은 후보를 선택해 주세요.')
    product=next((p for p in product_db.load_products() if p.id==product_id),None)
    selected=next(x for x in first['catalog_lookup']['front_candidates'] if x['id']==product_id)
    if not product or not product_db.fresh(product) or selected.get('source_sha256')!=product.source.sha256:raise ValueError('상품 정보가 변경되었거나 오래되었습니다. 다시 촬영해 주세요.')
    updated=copy.deepcopy(first);record=product.model_dump(mode='json')
    updated.update(catalog_record=record,is_capture_request=False,catalog_lookup={'status':'matched','product':record,'candidates':[],'method':'user_confirmed_front_candidate'})
    result=describe_facts([updated],profile)
    result['identity_confirmation']='user_confirmed_front_candidate'
    return result,[updated]


def describe_facts(facts,profile):
    return refine(_describe_facts(facts,profile),profile,facts)


def _describe_facts(facts,profile):
    if len(facts)==1:
        fact=facts[0]
        if fact.get('catalog_record'):
            result=product_db.describe_catalog(fact['catalog_record'],profile)
            if result:
                if fact['catalog_lookup'].get('method')=='user_confirmed_front_candidate':
                    result['identity_confirmation']='user_confirmed_front_candidate'
                    result['source_scope_note']+=' 앞면 후보에서 사용자가 직접 선택한 상품입니다.'
                result['catalog_lookup']=product_db.public_lookup(fact['catalog_lookup']);return result
            stale=copy.deepcopy(fact);stale['catalog_lookup'].update(status='stale',product=None)
            return capture_request(stale,profile)
        if fact.get('is_capture_request'):return capture_request(fact,profile)
        result=pipeline.describe_facts(facts,profile)
        result.update(source_mode='label',catalog_lookup=product_db.public_lookup(fact.get('catalog_lookup',{'status':'not_found'})))
        return result
    # Re-photographing is an explicit label check. Keep source types distinct.
    first,second=facts;catalog=first.get('catalog_record');match=second.get('catalog_lookup',{})
    if catalog:
        same=match.get('product',{}).get('id')==catalog['id'] if match.get('product') else False
        visual=exact_visual_link(first['identity_view'],second['identity_view'],[first['image_id'],second['image_id']]) if first.get('identity_view') and second.get('identity_view') else None
        if match.get('status') in {'conflict','ambiguous'} or second['verified'].get('variant_ambiguous') or second['verified'].get('identity_conflict'):same=False;visual=None
        if not same and not visual:
            result=pipeline.describe_facts([second],profile)
            result.update(merge_blocked=True,label_only=True,source_mode='label',catalog_lookup=product_db.public_lookup(match),
                source_scope_note='추가 사진의 표시만 분석했습니다. 앞서 찾은 DB 상품과 같은지 확인되지 않아 DB 성분 정보를 합치지 않았습니다.')
            return result
        # Use the actual label response alone; no unobserved catalog fact is promoted to OCR.
        result=pipeline.describe_facts([second],profile)
        old=product_db.describe_catalog(catalog,profile)
        if old:
            # Preserve earlier positive warnings as clearly separate DB information.
            positive=[x['allergen'] for x in old['allergen_results'] if x['decision']=='CONTAINS']
            if positive:result['speech']='이전 상품 DB에는 '+', '.join(positive)+' 함유 표시가 있었습니다. '+result['speech']
            result['previous_catalog']={'product_name':catalog['name'],'source':catalog['source'],'allergen_results':old['allergen_results']}
            old_decisions={x['allergen']:x['decision'] for x in old['allergen_results']}
            contradictory=[x for x in result['allergen_results'] if x['decision'] in {'CONTAINS','MAY_CONTAIN'} and old_decisions.get(x['allergen']) in {'CONTAINS','MAY_CONTAIN'} and x['decision']!=old_decisions[x['allergen']]]
            if contradictory:
                for item in contradictory:item['decision']='UNKNOWN';item['source_conflict']=True
                result.update(priority='unknown',needs_additional_image=True,requested_region='제품명·맛·용량과 최신 원재료·알레르기 표시',source_conflict=True)
                result['speech']='상품 DB와 촬영한 알레르기 표시의 내용이 달라 판단을 보류합니다. '+result['speech']+' 현재 포장지나 제조사 정보를 다시 확인해 주세요.'
        result.update(source_mode='label',catalog_lookup=product_db.public_lookup(match),source_scope_note='추가 촬영한 표시사항 기준 안내입니다. 이전 DB 정보와 사진의 정보는 별도로 표시하며, 현재 사진에서 확인하지 못한 항목은 보류합니다.')
        return result
    # Without a catalog answer there are no DB food facts to merge.
    if first.get('is_capture_request'):
        visual=exact_visual_link(first['identity_view'],second['identity_view'],[first['image_id'],second['image_id']]) if first.get('identity_view') and second.get('identity_view') else None
        if visual and match.get('status') not in {'conflict','ambiguous'}:
            result=pipeline.describe_facts(facts,profile)
            result['source_scope_note']='두 사진의 정확한 겹침을 확인했습니다. 알레르기·성분 안내는 추가 사진에서 대조한 정보만 사용합니다.'
        else:
            result=pipeline.describe_facts([second],profile)
            result['source_scope_note']='추가 촬영한 사진 한 장의 표시정보입니다. 첫 사진은 상품이 확정되지 않아 성분 정보를 합치지 않았습니다.'
    else:result=pipeline.describe_facts(facts,profile)
    if result.get('merge_blocked'):
        # A readable second label still has value even without a product link.
        # Analyze it independently; never silently reuse the first food facts.
        result=pipeline.describe_facts([second],profile)
        result.update(merge_blocked=True,label_only=True,
            source_scope_note='이번 추가 사진의 표시만 확인했습니다. 두 사진이 같은 상품인지 확인되지 않아 정보를 합치지 않았습니다.')
    result.update(source_mode='label',catalog_lookup=product_db.public_lookup(match))
    return result


def analyze(data,profile,previous=None,*,allow_generation=True,front_mode='full'):
    if front_mode not in {'quick','full'}:raise ValueError('앞면 검색 모드가 올바르지 않습니다.')
    if previous and len(previous)>=2:raise ValueError('한 번의 분석에는 최대 두 장까지 사용할 수 있습니다. 새 분석을 시작해 주세요.')
    emit('preparing');started=time.perf_counter();normalized,meta=prepare_image(data)
    if previous and any(x['image_id']==meta['sha256'][:16] for x in previous):raise ValueError('이미 확인한 사진입니다. 표시사항의 다른 부분이 보이는 사진을 추가해 주세요.')
    identity_retry=bool(previous and len(previous)==1 and previous[0].get('is_capture_request'))
    front_scan=not previous or identity_retry
    emit('ocr');ocr=read_image(normalized);codes=decode_barcodes(normalized)
    observation=product_db.identity(ocr,codes)
    emit('catalog')
    products=None
    try:
        products=product_db.load_products()
        match=product_db.lookup(observation,products,precise_only=True)
    except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
    from .identity_brands import needs_brand_recovery
    front_allowed=front_scan and match['status'] not in {'unavailable','conflict','stale'} and not label_visible(ocr) and not ocr.get('empty_image')
    quick_deferred=False;first_candidate_seconds=None
    if front_allowed and front_mode=='quick' and not match['product']:
        from .front_lookup import early_candidate_ready
        try:basic_match=product_db.lookup(observation,products)
        except (OSError,ValueError,TypeError):basic_match=match
        if early_candidate_ready(observation,basic_match,products or []):
            match=basic_match;quick_deferred=True
            first_candidate_seconds=round(time.perf_counter()-started,3)
            # Confirmation candidates are ready. The caller may explicitly
            # restart this image in full mode for the existing extra OCR path.
            front_scan=False;front_allowed=False
    brand_attempted=False
    if front_allowed and needs_brand_recovery(match,observation,products or [],allow_missing_quantity=True):
        emit('detail');region=read_front_brand_region(normalized,ocr);brand_attempted=region.get('attempted',False)
        ocr={**ocr,'lines':ocr['lines']+region['lines'],'front_brand_region':{k:v for k,v in region.items() if k not in {'lines','seed'}},'cache_hit':ocr.get('cache_hit',False) and region.get('cache_hit',False)}
        observation=product_db.identity(ocr,codes)
        try:match=product_db.lookup(observation,products,precise_only=True)
        except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
    if front_allowed and not match['product'] and match['status'] not in {'unavailable','conflict','stale'} and not label_visible(ocr) and early_quantity_eligible(ocr,products or []):
        emit('detail')
        try:early=read_front_quantities(normalized,ocr)
        except (RuntimeError,OSError,ValueError,ImportError):early={'lines':[],'cache_hit':True}
        ocr={**ocr,'lines':ocr['lines']+early['lines'],'front_early_quantity':True,'cache_hit':ocr.get('cache_hit',False) and early.get('cache_hit',False)}
        observation=product_db.identity(ocr,codes)
        try:match=product_db.lookup(observation,products,precise_only=True)
        except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
    # The whole package pass replaces four unconditional overlapping scans.
    # Exact identity is cheap to try between passes; fuzzy suggestions run once.
    if front_scan and not match['product'] and match['status']!='unavailable' and not label_visible(ocr) and not ocr.get('empty_image'):
        emit('detail')
        enlarged=read_front_image(normalized)
        ocr={**ocr,'lines':ocr['lines']+enlarged['lines'],'front_object_pass':{'crop_box':enlarged.get('crop_box'),'scale':enlarged.get('scale')},'cache_hit':ocr.get('cache_hit',False) and enlarged.get('cache_hit',False)}
        observation=product_db.identity(ocr,codes)
        try:match=product_db.lookup(observation,products,precise_only=True)
        except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
    if front_scan and not match['product'] and match['status']!='unavailable' and not label_visible(ocr) and not ocr.get('empty_image'):
        try:latin=read_front_quantities(normalized,ocr)
        except (RuntimeError,OSError,ValueError,ImportError):latin={'lines':[],'available':False,'cache_hit':True}
        ocr={**ocr,'lines':ocr['lines']+latin['lines'],'front_english_available':latin.get('available',False),'cache_hit':ocr.get('cache_hit',False) and latin.get('cache_hit',False)}
        observation=product_db.identity(ocr,codes)
        try:match=product_db.lookup(observation,products,precise_only=True)
        except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
    if not match['product'] and match['status']!='unavailable':
        try:match=product_db.lookup(observation,products)
        except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
    front_vision_info = None
    if front_scan:
        match, front_vision_info = visual_front_candidates(data, ocr, match, products,
                                                          allow_generation=allow_generation)
    # Sideways lettering must be reread rather than classified as an absent SKU.
    # These passes do not enter the ingredient/allergen verification pipeline.
    from .front_orientation import should_rotate,read_rotation,named_candidate
    if front_scan and not match.get('front_vision_review_required') and not label_visible(ocr) and should_rotate(ocr,match):
        for angle in (90,270,180):
            emit('detail')
            try:rotated=read_rotation(normalized,angle)
            except (RuntimeError,OSError,ValueError,ImportError):continue
            ocr={**ocr,'lines':ocr['lines']+rotated['lines'],
                 'front_rotations':ocr.get('front_rotations',[])+[angle],
                 'cache_hit':ocr.get('cache_hit',False) and rotated.get('cache_hit',False)}
            observation=product_db.identity(ocr,codes)
            try:match=product_db.lookup(observation,products)
            except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
            if match.get('product') or named_candidate(match,observation,products or []) or match.get('resolution')=='catalog_not_found':break
    recover_brand=front_scan and not match.get('front_vision_review_required') and not match.get('front_vision_suggestions') and needs_brand_recovery(match,observation,products or [])
    if recover_brand and not brand_attempted and not label_visible(ocr):
        emit('detail');region=read_front_brand_region(normalized,ocr)
        ocr={**ocr,'lines':ocr['lines']+region['lines'],'cache_hit':ocr.get('cache_hit',False) and region.get('cache_hit',False)}
        observation=product_db.identity(ocr,codes)
        try:match=product_db.lookup(observation,products)
        except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
        recover_brand=needs_brand_recovery(match,observation,products or [])
    # Four tiles are a recovery path only when the cheap views found no named
    # candidate. Missing quantity on an already-named package asks for a retake.
    if front_scan and not match.get('front_vision_review_required') and not match['product'] and (not match.get('front_candidates') or recover_brand) and match['status'] not in {'unavailable','conflict','stale'} and len(ocr['lines'])>=2 and not label_visible(ocr) and not ocr.get('empty_image'):
        emit('detail');detail=read_image(normalized,detailed=True)
        ocr={**ocr,'lines':ocr['lines']+detail['lines'],'front_detail_recovery':True,'cache_hit':ocr.get('cache_hit',False) and detail.get('cache_hit',False)}
        observation=product_db.identity(ocr,codes)
        try:match=product_db.lookup(observation,products)
        except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
        # A newly read brand can complete the existing quantity proof. Do not
        # run another recognizer after an already exact identity match.
        if not match['product']:
            try:recovered=read_front_quantities(normalized,detail)
            except (RuntimeError,OSError,ValueError,ImportError):recovered={'lines':[],'cache_hit':True}
            ocr={**ocr,'lines':ocr['lines']+recovered['lines'],'cache_hit':ocr.get('cache_hit',False) and recovered.get('cache_hit',False)}
            observation=product_db.identity(ocr,codes)
            try:match=product_db.lookup(observation,products)
            except (OSError,ValueError,TypeError):match={'status':'unavailable','product':None,'candidates':[],'method':None}
    if not match['product'] and match.get('front_candidates'):
        from .front_guidance import capture_guidance
        match['capture_guidance']=capture_guidance(observation,match['front_candidates'],products or [])
    match.update(front_scan_mode=front_mode,front_scan_deferred=quick_deferred)
    if quick_deferred:match['front_candidate_stage']='basic_ocr'
    fact=empty_fact(data,meta,ocr,observation,match)
    if front_vision_info:
        fact['front_vision'] = front_vision_info
        if front_vision_info.get('status') == 'complete':
            fact['cache_hit'] = fact['cache_hit'] and bool(front_vision_info.get('cache_hit'))
    # A retake after an unconfirmed front is a new single-image identity check.
    # Never borrow a missing quantity or food fact from the earlier photo.
    front_retake=identity_retry and not label_visible(ocr)
    if front_retake:previous=None
    if previous and not label_visible(ocr):
        emit('detail')
        detail=read_image(normalized,detailed=True)
        ocr={**ocr,'lines':ocr['lines']+detail['lines']}
        if not label_visible(ocr):
            raise ValueError('추가 사진에서 원재료·알레르기 표시를 읽지 못했습니다. 상품 뒷면의 표시를 카메라와 평행하게 놓고 글자가 크게 보이도록 가까이 촬영해 주세요. 기존 결과는 유지됩니다.')
    if previous or (not match['product'] and not match.get('front_candidates') and label_visible(ocr)
                    and not (front_vision_info and front_vision_info.get('status') == 'unavailable')):
        extracted=pipeline.extract_image(data) if allow_generation else pipeline.extract_image(data,allow_generation=False)
        fact.update(extracted);fact['identity_view']=identity_view(data)
        # On extra photo, always use its label rather than a second DB-only answer.
        if previous:fact['catalog_record']=None
    elif not match['product']:fact['is_capture_request']=True
    emit('personalizing');facts=list(previous or [])+[fact];result=describe_facts(facts,profile)
    if front_retake:
        result['front_retake']=True
        result['source_scope_note']+=' 앞면 재촬영은 이번 사진 한 장으로 다시 확인했으며 이전 미확정 사진의 정보를 합치지 않았습니다.'
    if fact.get('is_capture_request') and ocr.get('empty_image'):
        result['speech']='화면이 단색으로 보여 상품 글자를 읽지 못했어요. 카메라 덮개를 열고 상품의 이름과 용량이 보이는 앞면을 화면 가운데에 비춰 주세요.'
        result['requested_region']='상품 이름·맛·용량이 보이는 앞면'
        result['capture_quality']='constant_frame'
    result.update(analysis_id=uuid.uuid4().hex,cache_hit=fact['cache_hit'],model='local-catalog' if result.get('source_mode') in {'catalog','capture_request'} else result.get('model',fact.get('model',pipeline.MODEL)),
        latency_seconds=round(time.perf_counter()-started,3),images=[{'image_id':x['image_id'],'size':x['image_meta']['size'],'ocr_lines':len(x['ocr']['lines'])} for x in facts])
    result.update(front_scan_mode=front_mode,front_scan_deferred=quick_deferred)
    if first_candidate_seconds is not None:result.update(front_candidate_stage='basic_ocr',first_candidate_seconds=first_candidate_seconds)
    if front_vision_info:
        result['front_vision'] = front_vision_info
        if front_vision_info.get('status') == 'complete':
            result['identity_model'] = front_vision_info['model']
        if match.get('front_vision_review_required'):
            reason = match['front_review_reason']
            instruction = {'multiple_products': '확인할 상품 한 개만 카메라 앞에 놓고 앞면을 다시 비춰 주세요.',
                           'foreign_market': '판매 국가가 다른 포장일 수 있어요. 현재 상품의 한글 원재료·알레르기 표시를 비춰 주세요.',
                           'not_food_package': '식품 포장인지 확인이 필요해요. 상품 앞면을 다시 비춰 주세요.'}[reason]
            result.update(identification_status='visual_review_required', capture_summary='상품 구분 추가 확인',
                          speech=instruction, next_capture_instruction=instruction,
                          requested_region='상품 한 개의 앞면' if reason != 'foreign_market' else '현재 상품의 한글 원재료·알레르기 표시')
    return result,facts
