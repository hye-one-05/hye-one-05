"""Small execution provenance from server-held facts, never additional food facts."""

ROLES=('label_extraction','label_region_selection','front_candidate_support')


def _model(record):
    value=record.get('model')
    if not isinstance(value,str) or not value.strip() or len(value)>160:return None
    if value.startswith(('local-','paddle','stored-')) or value in {'disabled','fixture'}:return None
    version=record.get('model_version')
    return version if isinstance(version,str) and version.strip() and len(version)<=160 else value


def _ocr_verified(fact):
    """At least one supported item, not a claim that all fields are verified."""
    ocr=fact.get('ocr') or {};verified=fact.get('verified') or {}
    lines=[line for key in ('lines','detail_lines','ingredient_lines','allergen_lines')
           for line in ocr.get(key,[]) if isinstance(line,dict)]
    for item in verified.get('evidence',[]):
        if item.get('status')!='OCR_SUPPORTED' or not fact.get('image_id') or item.get('image_id')!=fact['image_id']:continue
        for support in item.get('lines',[]):
            if not isinstance(support,dict) or not support.get('text'):continue
            if any(support.get('id') is not None and support.get('id')==line.get('id')
                   and support.get('text')==line.get('text') and support.get('polygon')==line.get('polygon')
                   for line in lines):return True
    return False


def vlm_processing(facts,*,reused=False):
    """Summarize successful explicit stages; default display models are ignored.

    Sessions add one photo per request. Earlier photos are reused, and describe,
    confirmation and single-photo replay requests explicitly set ``reused``.
    ``ocr_verified`` means some real evidence is supported, never all fields.
    """
    facts=[fact for fact in facts if isinstance(fact,dict)]
    successes=[];unavailable=set();ocr_verified=False
    historical=bool(facts) and all(f.get('replay_mode') is True and f.get('public_demo_id') for f in facts)
    for index,fact in enumerate(facts):
        stored=fact.get('replay_mode') is True and bool(fact.get('public_demo_id'))
        reuse=reused or index<len(facts)-1
        ocr_verified=ocr_verified or _ocr_verified(fact)
        def add(role,record,*,cached=False):
            model=_model(record)
            if model:successes.append((role,model,'stored_replay' if stored else 'cached' if reuse or cached else 'live'))
        # Real pipeline facts carry the parsed observation plus original model
        # response/attempts. A stored public label snapshot is explicitly marked.
        model=_model(fact)
        primary=(model and isinstance(fact.get('observation'),dict) and bool(fact['observation'])
                 and (stored or bool(fact.get('raw_response')) or bool(fact.get('provider_attempts'))))
        if primary and not fact.get('fallback_used'):
            # Cached-primary verification can make the aggregate cache flag
            # false when a supplementary ROI call fails or is newly generated.
            add('label_extraction',fact,cached=fact.get('cache_hit') is True or 'request_latency_seconds' in fact)
        elif fact.get('fallback_used') and fact.get('fallback_reason') in {'provider_unavailable','network_unavailable'}:
            unavailable.add('label_extraction')
        region=fact.get('region_recovery') or {}
        if region.get('status') in {'complete','multiple_products'} and isinstance(region.get('plan'),dict):
            if isinstance(region['plan'].get('regions'),list):
                add('label_region_selection',region,cached=region.get('cache_hit') is True)
        elif region.get('status') in {'provider_unavailable','unreadable_region','not_cached'}:
            unavailable.add('label_region_selection')
        front=fact.get('front_vision') or {}
        if front.get('status')=='complete':
            add('front_candidate_support',front,cached=front.get('cache_hit') is True)
        elif front.get('status') in {'unavailable','not_cached'}:
            unavailable.add('front_candidate_support')
    states={state for _,_,state in successes}
    status=('stored_replay' if historical else 'live' if 'live' in states else
            'cached' if 'cached' in states else 'stored_replay' if 'stored_replay' in states else
            'unavailable' if unavailable else 'not_used')
    models=list(dict.fromkeys(model for _,model,_ in successes))
    used={role for role,_,_ in successes}
    return {'status':status,'model':models[0] if len(models)==1 else None,'models':models,
            'roles':[role for role in ROLES if role in used],'ocr_verified':ocr_verified,
            'unavailable_roles':[role for role in ROLES if role in unavailable]}
