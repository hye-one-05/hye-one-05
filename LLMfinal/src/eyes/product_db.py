"""Small, reviewed product catalog; identity evidence is separate from food facts."""
from datetime import datetime,timezone,timedelta
import json,re,unicodedata
from typing import Literal
from pathlib import Path
from pydantic import BaseModel,ConfigDict,Field,model_validator
from .config import ROOT,LOCAL,ALLERGENS
from .catalog_allergy import mentions,NEGATIVE

SEED_PATH=ROOT/'data/products/catalog.json'
MAX_AGE_DAYS=90


def normalized(value):return ''.join(c for c in unicodedata.normalize('NFKC',value).casefold() if c.isalnum())


def valid_gtin(value):
    if not isinstance(value,str) or len(set(value))==1 or not re.fullmatch(r'[0-9]{8}|[0-9]{12,14}',value):return False
    return (10-sum(int(x)*(3 if i%2==0 else 1) for i,x in enumerate(value[-2::-1]))%10)%10==int(value[-1])


class Source(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:str
    name:str
    url:str
    retrieved_at:datetime
    sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
    locator:str
    @model_validator(mode='after')
    def valid_source(self):
        if not self.url.startswith('https://') or not self.retrieved_at.tzinfo:raise ValueError('HTTPS source and timezone required')
        return self


class Declaration(BaseModel):
    model_config=ConfigDict(extra='forbid')
    allergen:str
    kind:str
    quote:str=Field(min_length=1)
    @model_validator(mode='after')
    def supported(self):
        if self.allergen not in ALLERGENS or self.kind not in {'CONTAINS','MAY_CONTAIN'} or self.allergen not in mentions(self.quote):raise ValueError('Literal, known allergen declaration required')
        if NEGATIVE.search(self.quote):raise ValueError('Negative or zero claim is not a positive declaration')
        return self


class CatalogSugar(BaseModel):
    model_config=ConfigDict(extra='forbid')
    value_g:float=Field(ge=0)
    basis:str=Field(min_length=1)
    quote:str=Field(min_length=1)


class Product(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:str=Field(pattern=r'^[a-z0-9_-]{1,80}$')
    name:str=Field(min_length=2,max_length=120)
    family:str=Field(min_length=2)
    aliases:list[str]=Field(min_length=1)
    brand:str=Field(min_length=1)
    brand_aliases:list[str]=Field(min_length=1)
    variant:str|None=None
    quantity:str=Field(min_length=2)
    country:str
    barcodes:list[str]=Field(default_factory=list)
    declarations:list[Declaration]=Field(default_factory=list)
    ingredients:str|None=None
    sugar:CatalogSugar|None=None
    precaution_text:str|None=None
    allergy_text:str|None=None
    nutrition_text:str|None=None
    food_type:str|None=None
    catalog_group:Literal['snack','beverage']|None=None
    manufacturer:str|None=None
    report_number:str|None=None
    match_policy:Literal['name_brand_quantity_or_barcode','barcode_only','front_ocr_or_barcode']='name_brand_quantity_or_barcode'
    review_method:Literal['manual','automated_public_record']='manual'
    source:Source
    reviewed:bool=False
    require_label_verification:bool=False
    review_note:str
    @model_validator(mode='after')
    def exact_identity(self):
        if any(not valid_gtin(x) for x in self.barcodes):raise ValueError('Invalid GTIN checksum')
        if any(len(normalized(x))<2 for x in self.aliases):raise ValueError('Alias too broad')
        if not quantities(self.quantity):raise ValueError('Quantity needs a unit')
        if self.match_policy=='barcode_only' and not self.barcodes:raise ValueError('Barcode-only catalog entry needs a valid code')
        if self.review_method=='automated_public_record' and (self.match_policy not in {'barcode_only','front_ocr_or_barcode'} or not self.require_label_verification):raise ValueError('Bulk public records require conservative identity and label recheck')
        return self


def load_products(*,include_disabled=False):
    products=[]
    for path in [SEED_PATH,SEED_PATH.with_name('haccp_verified.json'),LOCAL/'catalog/reviewed.json']:
        if not path.exists():continue
        rows=json.loads(path.read_text(encoding='utf-8'))
        products.extend(Product.model_validate(row) for row in rows)
    if len({x.id for x in products})!=len(products):raise ValueError('Duplicate catalog ids')
    if include_disabled:return [x for x in products if x.reviewed]
    from .admin_store import product_controls
    disabled={k for k,v in product_controls().items() if v['disabled']}
    return [x for x in products if x.reviewed and x.id not in disabled]


def fresh(product,now=None):
    age=(now or datetime.now(timezone.utc))-product.source.retrieved_at
    return timedelta(days=-1)<=age<=timedelta(days=MAX_AGE_DAYS)


def quantities(text):
    return {(float(n),u.lower()) for n,u in re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(kg|mg|ml|g|l)\b',text,re.I)}


def identity(ocr,decoded_barcodes=()):
    high=[x for x in ocr.get('lines',[]) if x.get('confidence',0)>=.90]
    lines=[x for x in high if not any(x.get('partial_'+side) for side in ('left','right','top','bottom'))]
    text=' '.join(x['text'] for x in lines)
    # Only literal high-confidence digits or a locally decoded barcode, with GTIN checksum.
    codes={x for x in decoded_barcodes if valid_gtin(x)}
    for line in lines:
        digits=re.sub(r'\s','',line['text'])
        if valid_gtin(digits):codes.add(digits)
    return {'text':text,'normalized':normalized(text),'quantities':quantities(text),'barcodes':sorted(codes),'lines':lines,'front_lines':[x for x in ocr.get('lines',[]) if x.get('confidence',0)>=.70],'foreign_market':bool(re.search(r'수출용|export\s*only|imported\s*by|for\s*sale\s*in',' '.join(x['text'] for x in high),re.I))}


def _lookup_identified(observation,products,now=None):
    products=load_products() if products is None else products
    text=observation['normalized'];codes=set(observation['barcodes']);sizes=observation['quantities']
    # Bulk manufacturer names are not verified consumer brands. They cannot
    # participate in name matching or veto a verified name through a generic word.
    name_products=[p for p in products if p.match_policy=='name_brand_quantity_or_barcode']
    family_hits=[p for p in name_products if normalized(p.family) in text or any(normalized(a) in text for a in p.aliases)]
    candidates=[];conflicts=[];other_sizes=[]
    for p in products:
        barcode=bool(codes.intersection(p.barcodes))
        if p.match_policy!='name_brand_quantity_or_barcode' and not barcode:continue
        if codes and not barcode:continue
        alias=any(normalized(a) in text for a in p.aliases)
        brand=any(normalized(b) in text for b in p.brand_aliases)
        qty=bool(quantities(p.quantity).intersection(sizes))
        # Other product/flavour/size on the same image prevents a catalog answer.
        others=[x for x in family_hits if normalized(x.family) not in normalized(p.name) or
                (x.variant and normalized(x.variant) in text and normalized(x.variant) not in normalized(p.name))]
        conflicting_size=bool(sizes and sizes!=quantities(p.quantity))
        remainder=observation['text']
        for word in [p.family,*p.brand_aliases]:remainder=remainder.replace(word,'')
        tastes=[normalized(x) for x in re.findall(r'[가-힣]{1,12}맛',remainder) if x not in {'전통의맛','치킨맛'}]
        extra_taste=any(x not in normalized(p.name) and (not p.variant or normalized(p.variant) not in x) for x in tastes)
        extra_type=any(word in text and word not in normalized(p.name) for word in ['미니','저당','제로','매운','핫칠리'])
        if (barcode or alias) and (others or extra_taste or extra_type or (p.country=='KR' and observation.get('foreign_market')) or (conflicting_size and (barcode or len(sizes)>1))):conflicts.append(p);continue
        if alias and conflicting_size:other_sizes.append(p);continue
        if barcode or (alias and brand and qty and p.country=='KR'):
            candidates.append((p,'barcode' if barcode else 'ocr_name_brand_quantity'))
    if conflicts:return {'status':'conflict','product':None,'candidates':[p.name for p in conflicts],'method':None}
    if len(candidates)>1:return {'status':'ambiguous','product':None,'candidates':[p.name for p,_ in candidates],'method':None}
    if len(candidates)==1:
        p,method=candidates[0]
        if not fresh(p,now):return {'status':'stale','product':None,'candidates':[p.name],'method':method}
        return {'status':'matched','product':p.model_dump(mode='json'),'candidates':[],'method':method}
    return {'status':'conflict' if other_sizes else 'identity_incomplete' if family_hits else 'not_found','product':None,'candidates':sorted({p.name for p in family_hits}),'method':None}


def _lookup_front(observation,products=None,now=None,*,precise_only=False):
    products=load_products() if products is None else products
    result=_lookup_identified(observation,products,now)
    if result['status'] in {'matched','conflict','stale'} or observation['barcodes']:return result
    from .front_lookup import suggest
    suggestion=suggest(observation,products,precise_only=precise_only)
    if not suggestion:return result
    product=suggestion['product']
    if product:
        if not fresh(product,now):return {'status':'stale','product':None,'candidates':[product.name],'method':suggestion['method']}
        return {'status':'matched','product':product.model_dump(mode='json'),'candidates':[],'method':suggestion['method'],'identity_evidence':suggestion['evidence']}
    result['front_candidates']=[c for c in suggestion['candidates'] if any(p.id==c['id'] and fresh(p,now) for p in products)]
    return result


def lookup(observation,products=None,now=None,*,precise_only=False):
    products=load_products() if products is None else products
    result=_lookup_front(observation,products,now,precise_only=precise_only)
    from .front_resolution import annotate
    return annotate(observation,result,products)


def verified_product(record):
    p=Product.model_validate(record);source=p.source.model_dump(mode='json')
    evidence=[{'field':'allergen','value':x.allergen,'kind':x.kind,'quote':x.quote,'status':'CATALOG_SUPPORTED','source':source,'lines':[]} for x in p.declarations]
    return {'values':{'product_name':p.name,'net_quantity':p.quantity,'ingredients':p.ingredients},
            'allergens':[{'allergen':x.allergen,'kind':x.kind,'source_kind':'catalog'} for x in p.declarations],
            'sugar':{'value_g':p.sugar.value_g,'basis':p.sugar.basis} if p.sugar else None,'evidence':evidence}


def public_lookup(match):return {k:v for k,v in match.items() if k!='product'}


def describe_catalog(record,profile):
    from .personalization import describe
    p=Product.model_validate(record)
    if not p.reviewed or not fresh(p):return None
    result=describe([verified_product(record)],profile)
    result.update(source_mode='catalog',catalog_sources=[p.source.model_dump(mode='json')],
                  product_details={'brand':(p.manufacturer or p.brand).split('_')[0],'food_type':p.food_type,'ingredients':p.ingredients,'scope':'catalog'},
                  source_scope_note='상품 DB의 출처 정보를 안내합니다. 현재 포장지를 읽은 결과가 아니며, 원재료 변경·누락 가능성을 포함해 필요한 부분은 사진으로 재확인합니다.')
    if '상품 DB' not in result['speech']:result['speech']='상품 DB 기준으로 안내합니다. '+result['speech']
    if p.require_label_verification:
        result.update(needs_additional_image=True,requested_region='현재 포장의 제품명·맛·용량과 원재료·알레르기 표시')
        result['speech']+=' 현재 포장 버전을 확인할 수 없어 제품명과 알레르기 표시를 추가로 보여 주세요.'
    return result
