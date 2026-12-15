"""Bounded ingredient mappings with independent VLM/OCR and layout support.

No product IDs, evaluation annotations, fuzzy ingredient spelling, or absence
claims. These mappings describe a source ingredient, not ingestion safety.
"""
import re
import unicodedata

from .config import ALLERGENS
from .catalog_allergy import parse_declarations

VERSION='ingredient-support-v5.5'
MAPPING_SOURCE='https://www.ncdhhs.gov/milk-allergies/download?attachment='
MAPPING_SOURCES={'전란액':'https://www.korea.kr/briefing/policyBriefingView.do?newsId=148759208'}
ALIASES={a:a for a in ALLERGENS}
ALIASES.update({
    **{x:'우유' for x in ['전지분유','탈지분유','유크림','농축유청단백','분리유청단백','유청단백분말','분리유단백','가당연유']},
    **{x:'땅콩' for x in ['볶음땅콩분태','볶음땅콩','구운땅콩','땅콩분태','땅콩분말','땅콩가루','땅콩버터','땅콩페이스트']},
    **{x:'대두' for x in ['분리대두단백','분리대두단백너겟','탈지대두분말','대두분말']},
    **{x:'밀' for x in ['밀가루','소맥분','통밀가루','통밀분말']},
    '계란':'달걀','난류':'달걀','전란액':'달걀',
})
_JOIN_PREFIXES={term[:cut] for term in ALIASES for cut in range(2,len(term))}
_JOIN_SIGNAL=re.compile('(?:'+'|'.join(re.escape(term) for term in sorted(ALIASES,key=len,reverse=True))+')|(?:'+'|'.join(re.escape(prefix) for prefix in sorted(_JOIN_PREFIXES,key=len,reverse=True))+')$')
NEGATIVE=re.compile(r'미함유|비함유|함유하지|무첨가|불포함|미포함|사용하지|미사용|불사용|불검출|미검출|없|않|제거|제외|대신|대체|비교|대조|감소|줄였|기존제품|다른제품|권장|섭취기준')
PRECAUTION=re.compile(r'혼입|같은.{0,5}(시설|공장)|동일.{0,5}(시설|공장)|함유할수|함유가능')


def compact(text):
    return re.sub(r'\s','',unicodedata.normalize('NFKC',text or ''))


def _formal_contains(text):
    return bool(re.search(r'함유[·.,]*$',compact(text)) and parse_declarations(text)[1] is None)


def found_terms(text):
    text=compact(text)
    text=re.sub(r'^(?:원재료및함량|원재료구성|원재료명|원료구성|원료설계|원재료|성분명및함량)[:：]?','',text)
    found=[];occupied=[]
    for term in sorted(ALIASES,key=len,reverse=True):
        pattern=r'(?<![가-힣A-Za-z])'+re.escape(term)+r'(?=$|[^가-힣A-Za-z]|함유|포함)'
        for match in re.finditer(pattern,text):
            if any(match.start()<b and match.end()>a for a,b in occupied):continue
            occupied.append(match.span());found.append((term,ALIASES[term]))
    return found


def box(line):
    p=line['polygon'];return min(x for x,y in p),min(y for x,y in p),max(x for x,y in p),max(y for x,y in p)


def ingredient_windows(lines):
    """Keep literal rows plus at most three adjacent rows of one label section.

    Original line records remain attached to a joined window. Different OCR
    passes, columns, section headers, low confidence, cut tile edges and
    negative/precaution text cannot be joined into ingredient evidence.
    """
    ordered=sorted(lines,key=lambda item:(str(item.get('pass_id','full')),box(item)[1],box(item)[0]))
    stop=re.compile(r'^(?:영양|알레르기|알러지|혼입|제품명|상품명|품명|내용량|총내용량|중량|보관|포장재질|품목보고|소비기한|원재료|성분명|원료구성|원료설계|배합비율)')
    def eligible(line):
        return (line.get('confidence',0)>=.85 and not line.get('identity_only')
                and not line.get('partial_left') and not line.get('partial_right')
                and not NEGATIVE.search(compact(line['text']))
                and not PRECAUTION.search(compact(line['text'])))
    for index,first in enumerate(ordered):
        yield first
        if not eligible(first):continue
        if stop.search(compact(first['text'])) or _formal_contains(first['text']):continue
        if not _JOIN_SIGNAL.search(compact(first['text'])):continue
        if not any(heading_for(first,ordered,source) for source in ('ingredient_table','composition_statement')):continue
        block=[first]
        for following in ordered[index+1:index+3]:
            if not eligible(following) or stop.search(compact(following['text'])) or _formal_contains(following['text']):break
            if following.get('pass_id','full')!=first.get('pass_id','full'):break
            previous=block[-1];ax0,ay0,ax1,ay1=box(previous);bx0,by0,bx1,by1=box(following)
            h=max(8,ay1-ay0)
            if not (-h*.4<=by0-ay1<=h*1.5 and min(ax1,bx1)-max(ax0,bx0)>=.6*max(1,min(ax1-ax0,bx1-bx0))):break
            block.append(following)
            left=min(box(row)[0] for row in block);right=max(box(row)[2] for row in block)
            top=min(box(row)[1] for row in block);bottom=max(box(row)[3] for row in block)
            yield {**first,'text':' '.join(row['text'].strip() for row in block),
                   'confidence':min(row['confidence'] for row in block),
                   'polygon':[[left,top],[right,top],[right,bottom],[left,bottom]],
                   '_support_lines':list(block)}


def heading_for(candidate,lines,source):
    cx0,cy0,cx1,cy1=box(candidate);cx=(cx0+cx1)/2
    for heading in lines:
        if heading['confidence']<.7:continue
        text=compact(heading['text'])
        pattern=r'원재료명|원재료및함량|성분명및함량|원재료(?=[:：]|$)' if source=='ingredient_table' else r'원료설계|원료구성|원재료구성|원재료명|배합비율'
        if not re.search(pattern,text):continue
        if NEGATIVE.search(text) or PRECAUTION.search(text):continue
        x0,y0,x1,y1=box(heading);h=max(8,y1-y0)
        if not (y0-h*.4<=cy0<=y1+h*18 and x0-h*2<=cx<=x0+max((x1-x0)*6,h*35)):continue
        stopped=False
        for line in lines:
            sx0,sy0,sx1,sy1=box(line)
            if y1+h*.4<sy0<cy0:
                plain=compact(line['text'])
                # A formal contains list ends the ingredient paragraph before
                # the separate, possibly wrapped cross-contact warning.
                formal=_formal_contains(line['text'])
                in_column=sx0<=cx<=sx1+h*2 or formal and max(sx0,cx0)<min(sx1,cx1)
                if in_column and (formal or re.search(r'영양정보|영양성분|포장재질|품목보고번호|알레르기|혼입',plain)):
                    stopped=True;break
        if not stopped:return heading
    return None


def ratio_in(text,term):
    text=compact(text)
    match=re.search(re.escape(term)+r'(?:\([^)]{0,40}\))?(\d+(?:\.\d+)?)%',text)
    if not match:return None
    value=float(match.group(1));return value if 0<value<=100 else None


def invalid_ratio(text,term):
    """An explicit zero/malformed ratio cannot support positive membership."""
    pattern=re.escape(term)+r'(?:\([^)]{0,40}\))?([\d.,]+)%'
    for match in re.finditer(pattern,compact(text)):
        token=match.group(1)
        if not re.fullmatch(r'\d+(?:\.\d+)?',token) or not 0<float(token)<=100:return True
    return False


def supported_ingredients(observation,lines,image_id):
    """Return separate facts/evidence. Missing or contradictory input abstains."""
    mentions=list(observation.get('ingredient_mentions',[]))
    ingredients=observation['ingredients']
    if ingredients['status']=='visible':
        # Older raw responses can corroborate exact local terms without claiming
        # their entire long ingredient paragraph was OCR-verified.
        text=(ingredients.get('value') or '')+','+(ingredients.get('evidence_text') or '')
        for term,allergen in found_terms(text):
            mentions.append({'ingredient_text':term,'source_kind':'ingredient_table','evidence_text':term,'percent':None,'legacy_local_fragment':True})
    facts=[];evidence=[];seen=set()
    windows=list(ingredient_windows(lines)) if mentions else []
    terms_by_line={id(line):found_terms(line['text']) for line in windows
                   if line['confidence']>=.85 and not NEGATIVE.search(compact(line['text']))
                   and not PRECAUTION.search(compact(line['text']))}
    headings={}
    for mention in mentions:
        source=mention['source_kind'];target={a for t,a in found_terms(mention['ingredient_text'])}
        quote=mention['evidence_text']
        if not target or NEGATIVE.search(compact(quote)) or PRECAUTION.search(compact(quote)):continue
        quoted_terms=found_terms(quote)
        evidence_start=len(evidence)
        for line in windows:
            relevant=[(term,allergen) for term,allergen in terms_by_line.get(id(line),[])
                      if allergen in target and (term,allergen) in quoted_terms]
            if not relevant:continue
            text=line['text'];plain=compact(text)
            key=(id(line),source)
            if key not in headings:headings[key]=heading_for(line,lines,source)
            heading=headings[key]
            for term,allergen in relevant:
                # A recognition window may cut a longer word. Edge fragments
                # cannot supply an ingredient; use an overlapping whole token.
                if line.get('partial_left') and plain.startswith(term):continue
                if line.get('partial_right') and plain.endswith(term):continue
                if invalid_ratio(text,term) or invalid_ratio(quote,term):continue
                percent=None
                if source=='ingredient_table':
                    if not heading:continue
                else:
                    percent=ratio_in(text,term)
                    if percent is None or mention.get('percent') is None or abs(percent-mention['percent'])>.0001:continue
                    quoted_percent=ratio_in(quote,term)
                    if quoted_percent is None or abs(quoted_percent-percent)>.0001:continue
                    if not heading and not re.search(re.escape(term)+r'.{0,35}%함유',plain):continue
                    # Same region disagreeing on the percentage is not evidence.
                    bx0,by0,bx1,by1=box(line);conflict=False
                    for other in lines:
                        if other is line or other['confidence']<.85:continue
                        alternate=ratio_in(other['text'],term)
                        if alternate is None or abs(alternate-percent)<.0001:continue
                        ox0,oy0,ox1,oy1=box(other)
                        intersection=max(0,min(bx1,ox1)-max(bx0,ox0))*max(0,min(by1,oy1)-max(by0,oy0))
                        if intersection/max(1,min((bx1-bx0)*(by1-by0),(ox1-ox0)*(oy1-oy0)))>.5:conflict=True
                    if conflict:continue
                key=(allergen,source,term,percent)
                if key in seen:continue
                seen.add(key)
                record={'field':'allergen','value':allergen,'kind':'CONTAINS','status':'OCR_SUPPORTED',
                        'support_method':'ingredient_table_component' if source=='ingredient_table' else 'positive_composition_ratio',
                        'source_kind':source,'ingredient_text':term,'percent':percent,'quote':text,
                        'model_quote':quote,'image_id':image_id,'lines':line.get('_support_lines',[line]),
                        'context_heading':heading['text'] if heading else None,'verifier_version':VERSION}
                if term in MAPPING_SOURCES:record['mapping_source']=MAPPING_SOURCES[term]
                evidence.append(record);facts.append({'allergen':allergen,'kind':'CONTAINS','source_kind':source,'ingredient_text':term,'percent':percent})
        already_supported=any(f['allergen'] in target and f['source_kind']==source and compact(f['ingredient_text']) in compact(quote)
                              and (source!='composition_statement' or f['percent']==mention.get('percent')) for f in facts)
        if len(evidence)==evidence_start and not already_supported:
            for allergen in sorted(target):
                evidence.append({'field':'allergen','value':allergen,'kind':'CONTAINS','status':'UNSUPPORTED',
                                 'support_method':'ingredient_table_component' if source=='ingredient_table' else 'positive_composition_ratio',
                                 'source_kind':source,'ingredient_text':mention['ingredient_text'],'percent':mention.get('percent'),
                                 'quote':quote,'image_id':image_id,'lines':[],'verifier_version':VERSION})
    return facts,evidence
