"""Conservative automatic eligibility checks for public snack/drink snapshots.

Eligibility is not human verification of current packaging. Every imported row
requires exact barcode identity and a photograph of the current label.
"""
import hashlib,json,re,unicodedata
from collections import Counter,defaultdict
from .catalog_allergy import parse_declarations
from .product_db import Product,valid_gtin

def group(food_type):
    value=re.sub(r'[\s·ㆍ•.,/\-]','',unicodedata.normalize('NFKC',food_type or ''))
    if any(x in value for x in ['크림','식용유','콩기름','대두유','소스','당절임']):return None
    if any(value.startswith(x) for x in ['과자','초콜릿','준초콜릿','밀크초콜릿','패밀리밀크초콜릿','캔디']):return 'snack'
    if any(x in value for x in ['음료','우유','가공유','발효유','두유','액상차','과채주스','과채쥬스','커피']):return 'beverage'
    return None

def single_quantity(text):
    value=unicodedata.normalize('NFKC',text or '').replace('ℓ','l')
    match=re.fullmatch(r'\s*([0-9]+(?:\.[0-9]+)?)\s*(kg|mg|ml|g|l)\s*(?:\(\s*[0-9,]+(?:\.[0-9]+)?\s*kcal\s*\))?\s*',value,re.I)
    if not match or float(match[1])<=0:return None
    return format(float(match[1]),'g')+match[2].lower()

def meaningful(text):
    return bool(text and len(text.strip())>=2 and '\ufffd' not in text and re.sub(r'\s','',text) not in {'알수없음','없음','해당없음','미상','정보없음','상세이미지참조','상세설명참조','-','미기재'})

def signature(row):
    def clean(value):return re.sub(r'\s+','',unicodedata.normalize('NFKC',value or '')).casefold()
    return tuple(clean(row.get(k)) for k in ['report_number','name','quantity','ingredients_text','allergy_text'])

def screen(row):
    reasons=[];category=group(row.get('food_type'));quantity=single_quantity(row.get('quantity'))
    declarations,problem=parse_declarations(row.get('allergy_text'))
    if not category:reasons.append('outside_snack_drink_scope')
    if category=='beverage' and (not quantity or not quantity.endswith(('ml','l'))):reasons.append('non_liquid_or_unclear_drink_package')
    if not meaningful(row.get('ingredients_text')):reasons.append('ingredients_missing_or_placeholder')
    if problem:reasons.append('allergy_'+problem)
    if not quantity:reasons.append('quantity_missing_or_ambiguous')
    if not row.get('barcodes') or not all(valid_gtin(x) for x in row['barcodes']):reasons.append('valid_barcode_missing')
    if not meaningful(row.get('manufacturer')):reasons.append('manufacturer_missing')
    if not 2<=len(row.get('name',''))<=120 or any(x in row.get('name','').lower() for x in ['수출용','export only']):reasons.append('identity_out_of_scope')
    return reasons,category,quantity,declarations

def build_catalog(rows,existing=()):
    """Deduplicate snapshots, quarantine shared-code disagreements, then validate."""
    unique={};copies=0
    for row in rows:
        key=row['raw_record_sha256']
        if key in unique:copies+=1;continue
        unique[key]=row
    by_code=defaultdict(list)
    for row in unique.values():
        for code in row['barcodes']:by_code[code].append(row)
    conflicts={code for code,members in by_code.items() if len({signature(x) for x in members})>1}
    products=[];audit=[];used=set();preserved=[]
    for row in unique.values():
        reasons,category,quantity,declarations=screen(row)
        if set(row['barcodes'])&conflicts:reasons.insert(0,'conflicting_barcode_records')
        previous=next((p for p in existing if set(p.barcodes)&set(row['barcodes']) and p.review_method=='manual'),None)
        if previous and (previous.ingredients!=row['ingredients_text'] or {(d.allergen,d.kind) for d in previous.declarations}!={(d['allergen'],d['kind']) for d in declarations}):reasons.insert(0,'existing_catalog_fact_conflict')
        if not reasons:
            identity=json.dumps([row['report_number'],row['barcodes'],quantity],ensure_ascii=False,sort_keys=True)
            entry={'id':'haccp-'+hashlib.sha256(identity.encode()).hexdigest()[:24],'name':row['name'],'family':row['name'],'aliases':[row['name']],
                'brand':row['manufacturer'].split('_')[0].strip(),'brand_aliases':[row['manufacturer'].split('_')[0].strip()],
                'quantity':quantity,'country':'KR','barcodes':row['barcodes'],'declarations':declarations,'ingredients':row['ingredients_text'],
                'allergy_text':row['allergy_text'],'nutrition_text':row['nutrition_text'],'food_type':row['food_type'],'catalog_group':category,
                'manufacturer':row['manufacturer'],'report_number':row['report_number'],'match_policy':'front_ocr_or_barcode','review_method':'automated_public_record',
                'source':{'kind':'haccp','name':'HACCP 공공데이터 · 자동 형식검사 · 현재 표시 재확인 필요','url':row['source_url'],
                    'retrieved_at':row['retrieved_at'],'sha256':row['raw_record_sha256'],'locator':'품목보고번호 '+row['report_number']+'; 유형 '+row['food_type']+'; 원자료 갱신일 미제공'},
                'reviewed':True,'require_label_verification':True,
                'review_note':'공공데이터 원문을 엄격한 규칙으로 자동 검사한 기록입니다. 사람이 현행 포장/유통 여부를 검수한 자료가 아닙니다. 정확한 바코드 또는 고유한 앞면 제품명·용량 일치, 불확실하면 후보 확인 후 안내하며 현행 원재료·알레르기 표시를 재촬영합니다. 영양 원문은 보존하되 당류 수치를 자동 확정하지 않습니다.'}
            if previous:
                # Preserve the one independently inspected original item's identity policy.
                for key in ['id','family','aliases','brand','brand_aliases','variant','match_policy','review_method','review_note']:
                    entry[key]=getattr(previous,key)
                preserved.append(previous.id)
            try:product=Product.model_validate(entry)
            except ValueError:reasons.append('schema_validation_failed')
            else:
                if product.id in used:reasons.append('duplicate_product_identity')
                else:products.append(product.model_dump(mode='json'));used.add(product.id)
        audit.append({'sha256':row['raw_record_sha256'],'report_number':row['report_number'],'name':row['name'],'barcodes':row['barcodes'],'category':category,'status':'held' if reasons else 'eligible','reasons':reasons})
    # Existing manually reviewed HACCP rows absent from this collection are retained,
    # unless a newly observed source explicitly conflicts with that barcode.
    for previous in existing:
        if previous.id in used or previous.review_method!='manual':continue
        if set(previous.barcodes)&(conflicts|set(by_code)):continue
        products.append(previous.model_dump(mode='json'));preserved.append(previous.id)
    products.sort(key=lambda x:(x.get('catalog_group') or '',x['name'],x['id']))
    summary={'input_rows':len(rows),'unique_source_records':len(unique),'duplicate_source_copies':copies,'active_haccp_products':len(products),
        'by_group':dict(Counter(p.get('catalog_group') or 'previous' for p in products)),
        'held_records':sum(x['status']=='held' for x in audit),'primary_hold_reasons':dict(Counter(x['reasons'][0] for x in audit if x['reasons'])),
        'conflicting_barcodes':sorted(conflicts),'preserved_manual_records':sorted(set(preserved)),'records':audit}
    return products,summary
