"""Free CPU OCR retrieval. Approximate names are suggestions, never food facts."""
import json,re,unicodedata
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
from .config import ROOT
from .front_fields import canonical_text,name_components
from .identity_brands import brand_proof,literal_manufacturer_proof

INDEX=ROOT/'data/products/haccp_identity_index.json'
PACKAGE_ALIASES=ROOT/'data/products/front_aliases.json'
MARKERS=['제로','저당','무설탕','미니','매운','핫칠리','딸기','바나나','복숭아','초코','초콜릿','커피','바닐라','카라멜','치즈','어니언','망고']
FLAVOUR_GROUPS=(('어니언','양파'),('초코','초콜릿','쵸코'))
GENERIC=re.compile('유기농|프리미엄|저지방|무지방|국산|고소한|담백한|달콤한|검은콩|흰우유|우유|두유|요구르트|요거트|딸기|바나나|초코|초콜릿|복숭아|과자|음료|주스|쥬스|오리지널|플레인|가공유|농후|드링킹|맛')

@lru_cache(maxsize=8192)
def norm(text):return ''.join(c for c in re.sub(r'나초(?!코|콜릿)','나쵸',unicodedata.normalize('NFKC',text)).casefold() if c.isalnum())

def sizes(text):
    result=set()
    for value,unit in re.findall(r'(?<![\d.])([0-9]+(?:\.[0-9]+)?)\s*(kg|mg|ml|g|l)\b',unicodedata.normalize('NFKC',text),re.I):
        unit=unit.lower();scale={'kg':1000,'mg':.001,'l':1000}.get(unit,1)
        result.add((round(float(value)*scale,6),'ml' if unit in {'ml','l'} else 'g'))
    return result

@lru_cache(maxsize=1)
def _read_index(stamp):
    return json.loads(INDEX.read_text(encoding='utf-8')) if stamp else []

def identity_index():return _read_index(INDEX.stat().st_mtime_ns if INDEX.exists() else 0)

@lru_cache(maxsize=1)
def _read_package_aliases(stamp):
    rows=json.loads(PACKAGE_ALIASES.read_text(encoding='utf-8')).get('products',[]) if stamp else []
    return {item['product_id']:item for item in rows}


def alias_pattern(token):
    return r'(?<![A-Za-z0-9])'+r'\s*'.join(re.escape(part) for part in token.split())+r'(?![A-Za-z0-9])'


def package_alias_proof(product,lines,enrolled=None):
    """Source-bound package words retrieve a candidate, never automatic identity."""
    if enrolled is None:enrolled=_read_package_aliases(PACKAGE_ALIASES.stat().st_mtime_ns if PACKAGE_ALIASES.exists() else 0)
    item=enrolled.get(product.id)
    if not item or item['source_record_sha256']!=product.source.sha256:return []
    for tokens in item['all_of_alternatives']:
        proof=[]
        for token in tokens:
            supported=next((line for line in lines if line.get('confidence',0)>=.90
                            and not any(line.get('partial_'+side) for side in ('left','right','top','bottom'))
                            and re.search(alias_pattern(token),unicodedata.normalize('NFKC',line['text']),re.I)),None)
            if supported is None:break
            proof.append({'token':token,'quote':supported['text'],'line_id':supported.get('id'),
                          'confidence':supported['confidence'],'method':'source_bound_package_alias_candidate_only'})
        else:return proof
    return []


def early_candidate_ready(observation,match,products):
    """Only complete, confident names or enrolled package words stop extra OCR."""
    candidates=match.get('front_candidates',[])
    if match.get('product') or match.get('status') in {'unavailable','conflict','stale'} or not 1<=len(candidates)<=3:return False
    ids={candidate['id'] for candidate in candidates};high=norm(canonical_text(observation['text']))
    selected=[p for p in products if p.id in ids]
    if len(selected)!=len(ids):return False
    return all(package_alias_proof(p,observation.get('lines',[])) or
               (len(GENERIC.sub('',norm(p.name)))>=3 and
                (norm(p.name) in high or name_components(p,observation.get('lines',[]))))
               for p in selected)


def informative(name):return len(norm(name))>=6 and len(GENERIC.sub('',norm(name)))>=3

def flavour_equivalents(value):
    """Printed identity spellings only; these never establish ingredients."""
    return next((group for group in FLAVOUR_GROUPS if value in group),(value,))


def marker_conflict(observed,name):
    markers=set(MARKERS).union(word for group in FLAVOUR_GROUPS for word in group)
    return any(marker in observed and not any(word in name for word in flavour_equivalents(marker))
               for marker in markers)

def split_name_candidate(name,lines):
    """Two complete printed pieces can suggest a name even if OCR order flips.

    This is candidate retrieval only. It is intentionally not a full-name proof
    for automatic identity or permission to announce product food facts.
    """
    if not 4<=len(name)<=12:return False
    pieces={norm(line['text']) for line in lines if line.get('confidence',0)>=.90}
    return any(name[:cut] in pieces and name[cut:] in pieces for cut in range(2,len(name)-1))

def suggest(observation,products,guard=None,*,precise_only=False):
    """Return exact automatic identity or at most five confirmation candidates."""
    high=norm(canonical_text(observation['text']));raw=observation['text'];high_sizes=sizes(raw)
    lines=observation.get('front_lines',observation.get('lines',[]))
    soft_raw=' '.join(x['text'] for x in lines) or raw
    soft=norm(canonical_text(soft_raw)) or high
    if not soft or observation.get('foreign_market') or any(x in soft for x in ['수출용','exportonly','importedby','forsalein']):return None
    if any(x in soft for x in ['원재료','알레르기','알러지','영양성분','영양정보','제조시설','ingredients','nutritionfacts']):return None
    products=[p for p in products if p.match_policy!='barcode_only']
    producers={norm(b) for p in products if p.match_policy=='name_brand_quantity_or_barcode' for b in p.brand_aliases}
    prefixes=Counter(norm(p.name)[:3] for p in products if len(norm(p.name))>=5)
    families={norm(p.family) for p in products if p.match_policy=='name_brand_quantity_or_barcode' and 3<=len(norm(p.family))<=8}
    families.update(x for x,n in prefixes.items() if n>=2 and len(GENERIC.sub('',x))>=2)
    families-=producers
    guard=identity_index() if guard is None else guard
    known=[g for g in guard if len(g['normalized_name'])>=3 and len(GENERIC.sub('',g['normalized_name']))>=2 and g['normalized_name'] in soft]
    # Keep the most specific names; e.g. registered 오리지널 cannot stand in for
    # an unregistered 오리지널 제로 named in the broader public identity index.
    known=[g for g in known if not any(g['normalized_name']!=x['normalized_name'] and g['normalized_name'] in x['normalized_name'] for x in known)]
    longest={g['normalized_name'] for g in known}
    spans=[norm(x['text']) for x in lines]
    spans.extend(norm(' '.join(x['text'] for x in lines[i:i+3])) for i in range(len(lines)))
    spans=list(dict.fromkeys([soft,*spans]))
    ranked=[];proofs={p.id:name_components(p,observation.get('lines',[])) for p in products}
    enrolled=_read_package_aliases(PACKAGE_ALIASES.stat().st_mtime_ns if PACKAGE_ALIASES.exists() else 0)
    package_proofs={p.id:package_alias_proof(p,observation.get('lines',[]),enrolled) for p in products if p.id in enrolled}
    brands={p.id:brand_proof(p,observation.get('lines',[])) for p in products if not informative(p.name)}
    manufacturers={p.id:literal_manufacturer_proof(p,observation.get('lines',[])) for p in products
                   if not informative(p.name) and len(norm(p.name))>=3 and len(GENERIC.sub('',norm(p.name)))>=2}
    strong_ids={p.id for p in products if (informative(p.name) or brands.get(p.id) or manufacturers.get(p.id)) and (norm(p.name) in high or proofs[p.id])}
    for p in products:
        if strong_ids and p.id not in strong_ids:continue
        name=norm(p.name);aliases={name,*[norm(a) for a in p.aliases]}
        proof=proofs[p.id]
        package_proof=package_proofs.get(p.id,[])
        exact=any(a in soft for a in aliases if len(a)>=3) or bool(proof)
        if longest and exact and any(name in other and name!=other for other in longest):continue
        if high_sizes and sizes(p.quantity)!=high_sizes:continue
        # These package words do not create a global spelling translation.
        # Check all additional flavour words, including ones on the same line.
        alias_resolves_marker=bool(package_proof and marker_conflict(soft,name))
        marker_text=soft_raw
        for item in package_proof:marker_text=re.sub(alias_pattern(item['token']),' ',marker_text,flags=re.I)
        if marker_conflict(norm(canonical_text(marker_text)),name):continue
        remainder=norm(raw).replace(name,'')
        tastes=[norm(x) for x in re.findall(r'[가-힣]{2,12}맛',remainder)]
        if any(x not in name for x in tastes):continue
        if exact and not alias_resolves_marker:
            ranked.append((1,p,True));continue
        if package_proof:
            ranked.append((.96,p,False));continue
        if precise_only:continue
        # Fuzzy retrieval compares line spans, not a percentage that purports to
        # estimate recognition probability. Fuzzy candidates always need consent.
        targets=[name,*[name[len(f):] for f in families if name.startswith(f) and len(name[len(f):])>=4]]
        # Long registered names often contain marketing prefixes. A misspelled
        # distinctive final token is enough to offer a confirmation candidate,
        # but never establishes the complete product name for auto-confirmation.
        targets.extend(norm(word) for word in p.name.split()[-2:]
                       if len(norm(word))>=4 and len(GENERIC.sub('',norm(word)))>=3)
        def similarity(a,b):
            direct=SequenceMatcher(None,a,b)
            decomposed=SequenceMatcher(None,unicodedata.normalize('NFD',a),unicodedata.normalize('NFD',b))
            # quick_ratio is an upper bound, so this skips no qualifying match.
            return max(direct.ratio() if direct.quick_ratio()>=.75 else 0,
                       .9*decomposed.ratio() if .9*decomposed.quick_ratio()>=.75 else 0)
        family=norm(p.family)
        partial=(len(family)>=3 and (family in soft or soft in family) and len(soft)>=3) or any(len(s)>=3 and s not in producers and len(GENERIC.sub('',s))>=2 and s in name for s in spans) or split_name_candidate(name,lines)
        family_fuzzy=any(f in name and any(len(s)==len(f) and SequenceMatcher(None,f,s).ratio()>=.66 for s in spans) for f in families if len(f)>=3)
        ratio=0 if partial or family_fuzzy else max([similarity(t,s) for t in targets for s in spans if len(s)>=3] or [0])
        short_fuzzy=False
        if re.fullmatch(r'[가-힣]{3,4}',name) and len(GENERIC.sub('',name))>=3:
            decomposed=unicodedata.normalize('NFD',name)
            short_fuzzy=any(len(s)==len(name) and re.fullmatch(r'[가-힣]+',s)
                            and len(unicodedata.normalize('NFD',s))==len(decomposed)
                            and sum(a!=b for a,b in zip(decomposed,unicodedata.normalize('NFD',s)))==1
                            for s in spans)
        if not exact and not partial and not family_fuzzy and not(len(name)>=5 and ratio>=.75) and not short_fuzzy:continue
        if longest and not exact and not any(n in name for n in longest):continue
        score=1 if exact else .85 if partial else .7 if family_fuzzy else ratio*.8
        if 'original' in soft_raw.casefold() and '오리지널' in name:score+=.03
        ranked.append((score,p,exact))
    ranked.sort(key=lambda x:(-x[0],x[1].name,x[1].quantity,x[1].id))
    exact=[p for _,p,is_exact in ranked if is_exact and (norm(p.name) in high or proofs[p.id]) and sizes(p.quantity)==high_sizes]
    def details(p):
        item={'id':p.id,'name':p.name,'quantity':p.quantity,'manufacturer':p.manufacturer or p.brand,'source_sha256':p.source.sha256,'reason':'앞면 글자와 DB를 대조한 후보 · 제품과 용량 확인 필요'}
        if package_proofs.get(p.id):item['candidate_method']='source_bound_package_alias'
        return item
    if len(exact)==1:
        p=exact[0];name=norm(p.name)
        guard_hits=[g for g in known if not high_sizes or not g.get('quantity') or sizes(g['quantity'])==high_sizes]
        blocked=any(g['normalized_name']!=name or not g.get('eligible_ids') for g in guard_hits)
        # Generic milk/flavour words alone do not identify a branded product.
        if (informative(p.name) or brands.get(p.id) or manufacturers.get(p.id)) and len(ranked)==1 and not blocked and sizes(soft_raw)==high_sizes:
            method='front_ocr_enrolled_brand_name_quantity' if brands.get(p.id) else 'front_ocr_source_manufacturer_name_quantity' if manufacturers.get(p.id) else 'front_ocr_components_quantity' if proofs[p.id] and norm(p.name) not in high else 'front_ocr_exact_name_quantity'
            return {'product':p,'candidates':[],'method':method,'evidence':{'name':p.name,'quantity':p.quantity,'name_components':proofs[p.id],'brand_proof':brands.get(p.id),'manufacturer_proof':manufacturers.get(p.id),'ocr_lines':observation.get('lines',[])}}
    return {'product':None,'candidates':[details(p) for _,p,_ in ranked[:5]],'method':None} if ranked else None
