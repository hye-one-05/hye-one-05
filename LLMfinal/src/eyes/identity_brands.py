"""Provenance-recorded consumer-brand vocabulary, separate from food facts."""
import json,re,unicodedata
from functools import lru_cache
from pathlib import Path
from .config import ROOT
from .front_fields import normalize

PATH=ROOT/'data/products/identity_brands.json'
SOURCES=ROOT/'data/products/haccp_source_records.json'


@lru_cache(maxsize=1024)
def company_token(text):
    text=unicodedata.normalize('NFKC',text)
    text=re.sub(r'\(주\)|㈜|주식회사',' ',text).strip().split('/')[0]
    return normalize(text.split()[0]) if text else ''


@lru_cache(maxsize=4)
def _registry(path,stamp,source_stamp):
    if not stamp or not source_stamp:return []
    from .front_lookup import sizes
    sources=json.loads(SOURCES.read_text(encoding='utf-8'));entries=[]
    for item in json.loads(Path(path).read_text(encoding='utf-8'))['brands']:
        raw=sources.get(item.get('source_record_sha256'),{}).get('record',{})
        if company_token(raw.get('manufacture',''))!=normalize(item.get('manufacturer_token','')):continue
        if not item.get('source_image_url','').startswith('https://www.haccp.or.kr/'):continue
        if item['source_image_url'].replace('https://','http://',1)!=raw.get('imgurl1'):continue
        if not re.fullmatch('[0-9a-f]{64}',item.get('source_image_sha256','')):continue
        aliases=[a for a in item.get('aliases',[]) if len(normalize(a))>=4 and not sizes(a)]
        if aliases:entries.append({**item,'aliases':aliases})
    return entries


def enrolled_brands(product):
    token=company_token(getattr(product,'manufacturer',None) or product.brand)
    try:entries=_registry(str(PATH),PATH.stat().st_mtime_ns if PATH.exists() else 0,SOURCES.stat().st_mtime_ns if SOURCES.exists() else 0)
    except (OSError,ValueError,KeyError,TypeError):return []
    return [e for e in entries if normalize(e['manufacturer_token'])==token]


def adjacent(a,b):
    """Keep separate OCR pieces of one printed logo spatially connected."""
    if len(a.get('polygon',[]))!=4 or len(b.get('polygon',[]))!=4:return False
    ax,ay=zip(*a['polygon']);bx,by=zip(*b['polygon'])
    aw=max(ax)-min(ax);bw=max(bx)-min(bx);ah=max(ay)-min(ay);bh=max(by)-min(by)
    if min(aw,bw,ah,bh)<=0:return False
    # Same baseline, left-to-right, allowing overlapping detection boxes.
    horizontal=(min(bx)>=min(ax)+.6*aw and min(bx)-max(ax)<=2*max(ah,bh)
                and abs((min(ay)+max(ay)-min(by)-max(by))/2)<=.7*max(ah,bh))
    # Stacked logo words must substantially share the same column.
    overlap=max(0,min(max(ax),max(bx))-max(min(ax),min(bx)))
    vertical=(min(by)>=min(ay)+.6*ah and min(by)-max(ay)<=max(ah,bh)
              and overlap>=.5*min(aw,bw))
    return horizontal or vertical


def literal_logo(alias,lines):
    target=normalize(alias)
    strong=[x for x in lines if x.get('confidence',0)>=.90]
    # Whole OCR words only: substring corrections and fuzzy logos are excluded.
    direct=next((x for x in strong if normalize(x['text'])==target),None)
    if direct:return [direct]
    for a in strong:
        first=normalize(a['text'])
        if len(first)<2 or not target.startswith(first):continue
        remainder=target[len(first):]
        if len(remainder)<2:continue
        for b in strong:
            if a is not b and normalize(b['text'])==remainder and adjacent(a,b):return [a,b]
    return []


def brand_proof(product,lines):
    for entry in enrolled_brands(product):
        for alias in entry['aliases']:
            evidence=literal_logo(alias,lines)
            if evidence:
                return {'brand':alias,'manufacturer_token':entry['manufacturer_token'],
                        'source_record_sha256':entry['source_record_sha256'],
                        'source_enrollment':entry['reviewer_type'],
                        'method':'enrolled_brand_literal_ocr','lines':evidence}
    return None


@lru_cache(maxsize=2)
def _manufacturer_sources(stamp):
    return json.loads(SOURCES.read_text(encoding='utf-8')) if stamp else {}


def literal_manufacturer_proof(product,lines):
    """An observed complete source manufacturer is an identity field, not a brand.

    No short brand aliases are inferred from factory names or postal addresses.
    Only an entire, high-confidence OCR line matching a complete compact legal
    manufacturer name may support an otherwise literal name/quantity match.
    """
    if product.source.kind!='haccp' or not product.manufacturer:return None
    def legal_name(value):
        text=unicodedata.normalize('NFKC',value)
        text=re.sub(r'\(주\)|주식회사|유한회사','',text).strip()
        return text if re.fullmatch(r'[가-힣]{2,24}',text) and not text.endswith('공장') else None
    name=legal_name(product.manufacturer)
    if not name:return None
    try:
        sources=_manufacturer_sources(SOURCES.stat().st_mtime_ns if SOURCES.exists() else 0)
        source=sources.get(product.source.sha256,{}).get('record',{})
    except (OSError,ValueError,TypeError):return None
    if legal_name(source.get('manufacture',''))!=name or normalize(source.get('prdlstNm',''))!=normalize(product.name):return None
    support=[line for line in lines if line.get('confidence',0)>=.95 and legal_name(line.get('text',''))==name]
    if not support:return None
    return {'manufacturer':name,'source_record_sha256':product.source.sha256,
            'method':'source_manufacturer_literal_ocr','lines':support}


def needs_brand_recovery(match,observation,products,*,allow_missing_quantity=False):
    if match.get('product') or match.get('status') in {'conflict','stale','unavailable'}:return False
    from .front_lookup import informative,sizes
    ids={x['id'] for x in match.get('front_candidates',[])}
    for product in products:
        if product.id not in ids or informative(product.name):continue
        if not enrolled_brands(product) or brand_proof(product,observation['lines']):continue
        # Scheduling a small OCR crop may precede quantity recovery. This never
        # changes suggest()'s mandatory observed-quantity confirmation guard.
        if not allow_missing_quantity and sizes(product.quantity)!=sizes(observation['text']):continue
        if normalize(product.name) in normalize(observation['text']):return True
    return False
