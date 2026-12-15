"""Conservative OCR support checks. Agreement does not certify a product."""
import re
import unicodedata
from difflib import SequenceMatcher
from statistics import median
from .config import ALLERGENS
from .ingredient_evidence import supported_ingredients,found_terms,invalid_ratio


def normalize(text: str) -> str:
    return re.sub(r'[^\w가-힣]', '', unicodedata.normalize('NFKC', text).lower())


def canonical_allergen(value: str) -> str:
    if value.strip().startswith('조개류'):
        return '조개류'
    return {'계란': '달걀', '난류': '달걀', '굴': '조개류', '전복': '조개류', '홍합': '조개류'}.get(value.strip(), value.strip())


def has_negative_declaration(text: str) -> bool:
    """Explicit exclusion wording cannot substantiate a positive food claim.

    This is an abstention guard, not a proof of absence or a general Korean
    entailment model. Keep it narrower than ingredient_evidence.NEGATIVE,
    which also rejects comparisons, recommendations and substitution claims.
    """
    compact = normalize(text)
    return bool(re.search(
        r'미함유|비함유|함유하지|무첨가|불포함|미포함|미사용|불사용|불검출|미검출'
        r'|(?:함유|포함|사용|첨가|검출)(?:되(?:어)?(?:있)?지|하지|한것이)않'
        r'|(?:들어|들어가)(?:있지|지)않'
        r'|없(?:음|습니다|다|는|으며|을|어|으|고|지|었|$)', compact))


def _allergen_list(text: str) -> bool:
    """A summary heading supports literal list items, not arbitrary prose."""
    value = unicodedata.normalize('NFKC', text).strip()
    value = re.sub(r'^(?:알러지\s*성분|알레르기\s*(?:성분|유발\s*물질))\s*[:：]?\s*', '', value)
    value = re.sub(r'\([^)]*\)', '', value).strip(' •·ㆍ.*-:：')
    tokens = [token for token in re.split(r'[\s,，·ㆍ/、;；]+', value) if token]
    known = set(ALLERGENS) | {'아황산류'}
    return bool(tokens) and all(canonical_allergen(token) in known for token in tokens)


def reading_order(lines: list[dict]) -> list[dict]:
    """Cluster shared baselines before sorting columns; keep original line IDs."""
    rows=[]
    for line in sorted(lines,key=lambda x:sum(p[1] for p in x['polygon'])/len(x['polygon'])):
        center=sum(p[1] for p in line['polygon'])/len(line['polygon'])
        height=max(p[1] for p in line['polygon'])-min(p[1] for p in line['polygon'])
        if rows and abs(center-rows[-1]['center'])<=max(5,min(height,median(rows[-1]['heights']))*.45):
            rows[-1]['lines'].append(line);rows[-1]['heights'].append(height)
            rows[-1]['center']=median([sum(p[1] for p in x['polygon'])/len(x['polygon']) for x in rows[-1]['lines']])
        else:rows.append({'center':center,'heights':[height],'lines':[line]})
    return [line for row in rows for line in sorted(row['lines'],key=lambda x:min(p[0] for p in x['polygon']))]


def match_quote(quote: str | None, lines: list[dict], allow_short: bool = False) -> list[dict]:
    if not quote or not normalize(quote) or (len(normalize(quote)) < 2 and not allow_short):
        return []
    groups={}
    for line in lines:groups.setdefault(line.get('pass_id','full'),[]).append(line)
    if len(groups)>1:
        for group in groups.values():
            found=match_quote(quote,group,allow_short)
            if found:return found
        return []
    eligible = reading_order([line for line in lines if line['confidence'] >= .55])
    whole = ''
    spans = []
    for line in eligible:
        text = normalize(line['text'])
        spans.append((len(whole), len(whole) + len(text), line))
        whole += text
    start = whole.find(normalize(quote))
    if start < 0:
        return []
    end = start + len(normalize(quote))
    return [line for a, b, line in spans if a < end and b > start]


def _material_present(material: str, text: str) -> bool:
    synonyms=[material]+(['계란','난류'] if material=='달걀' else [])+(['굴','전복','홍합'] if material=='조개류' else [])
    return any(re.search(r'(?<![가-힣])'+re.escape(value)+r'(?=[\s,，·()\[\]{}:：]|함유|을|를|이|가|은|는|와|과|$)',text) for value in synonyms)


def _nearby_declaration(item: dict, lines: list[dict]) -> list[dict]:
    """Tolerate a typo in OTHER words, never in the requested allergen itself."""
    material=canonical_allergen(item['allergen']);quote=item['evidence_text']
    if not _material_present(material,quote):return []
    groups={}
    for line in lines:groups.setdefault(line.get('pass_id','full'),[]).append(line)
    if len(groups)>1:
        for group in groups.values():
            found=_nearby_declaration(item,group)
            if found:return found
        return []
    eligible=reading_order([x for x in lines if x['confidence']>=.55])
    markers=['혼입가능','같은제조시설','동일제조시설','함유할수'] if item['kind']=='MAY_CONTAIN' else ['함유']
    target=normalize(quote)
    for start,line in enumerate(eligible):
        block=[]
        for current in eligible[start:start+3]:
            if block:
                previous=block[-1];bottom=max(p[1] for p in previous['polygon']);top=min(p[1] for p in current['polygon'])
                height=max(p[1] for p in previous['polygon'])-min(p[1] for p in previous['polygon'])
                left=max(min(p[0] for p in previous['polygon']),min(p[0] for p in current['polygon']))
                right=min(max(p[0] for p in previous['polygon']),max(p[0] for p in current['polygon']))
                if top-bottom>height*1.5 or right<=left:break
            block.append(current);context=' '.join(x['text'] for x in block)
            if not _material_present(material,context):continue
            compact=normalize(context)
            if item['kind']=='MAY_CONTAIN' and '함유' in compact and '함유할수' not in compact:continue
            for marker in markers:
                end=compact.find(marker)
                if end<0:continue
                candidate=compact[:end+len(marker)]
                one_substitution=len(target)==len(candidate) and sum(a!=b for a,b in zip(target,candidate))<=1
                if one_substitution or SequenceMatcher(None,target,candidate,autojunk=False).ratio()>=.94:
                    return list(block)
    return []


def _known_list_token(token: str, known: set[str]) -> bool:
    # A missing comma may join exact list names; never repair the requested name.
    names='|'.join(re.escape(name) for name in sorted(known,key=len,reverse=True))
    return bool(re.fullmatch(f'(?:{names})+',token)) or any(
        len(token)==len(name) and sum(a!=b for a,b in zip(token,name))==1
        for name in known if len(name)>=2)


def _list_declaration(item: dict, lines: list[dict]) -> tuple[list[dict],str]:
    """Use an explicit OCR list; never repeat unsupported names from a VLM quote."""
    material=canonical_allergen(item['allergen'])
    if not _material_present(material,item['evidence_text']):return [],''
    groups={}
    for line in lines:groups.setdefault(line.get('pass_id','full'),[]).append(line)
    known=set(ALLERGENS)|{'아황산류','난류','계란'}
    marker=r'혼입\s*가능' if item['kind']=='MAY_CONTAIN' else r'함유'
    for group in groups.values():
        ordered=reading_order([x for x in group if x['confidence']>=.55])
        for start,first in enumerate(ordered):
            if not _material_present(material,first['text']):continue
            block=[first]
            for next_line in [None,*ordered[start+1:]]:
                if next_line is not None:
                    previous=block[-1];height=max(p[1] for p in previous['polygon'])-min(p[1] for p in previous['polygon'])
                    top=min(p[1] for p in next_line['polygon']);bottom=max(p[1] for p in previous['polygon'])
                    if top-bottom>height*1.5:break
                    left=max(min(p[0] for p in first['polygon']),min(p[0] for p in next_line['polygon']))
                    right=min(max(p[0] for p in first['polygon']),max(p[0] for p in next_line['polygon']))
                    narrow=min(max(p[0] for p in first['polygon'])-min(p[0] for p in first['polygon']),max(p[0] for p in next_line['polygon'])-min(p[0] for p in next_line['polygon']))
                    if narrow<=0 or (right-left)/narrow<.6:continue
                    block.append(next_line)
                context=' '.join(x['text'] for x in block);match=re.search(marker,context)
                if match:
                    prefix=context[:match.start()].lstrip('•·. *- ')
                    prefix=re.sub(r'\([^)]*\)','',prefix)
                    tokens=[normalize(x) for x in re.split(r'[,，·]',prefix) if normalize(x)]
                    if tokens and all(_known_list_token(t,known) for t in tokens) and _kind(context,block,group)==item['kind']:
                        return list(block),context[:match.end()].lstrip('•·. *- ')
                    break
                if len(block)>=8:break
    return [],''


def _kind(context: str, matches: list[dict], lines: list[dict]) -> str | None:
    compact = normalize(context)
    if has_negative_declaration(context):
        return None
    if any(word in compact for word in ['같은제조', '동일제조', '같은시설', '동일시설', '혼입가능', '함유할수', '함유가능']):
        return 'MAY_CONTAIN'
    if '함유' in compact:
        return 'CONTAINS'
    # Manufacturer summaries may list allergens under an explicit heading.
    # A heading never turns a negative or otherwise unclassified sentence into
    # a positive declaration merely because an allergen name occurs nearby.
    if not _allergen_list(context):
        return None
    for match in matches:
        top = min(p[1] for p in match['polygon'])
        left = min(p[0] for p in match['polygon'])
        for line in lines:
            text = normalize(line['text'])
            if not any(label in text for label in ['알러지성분', '알레르기성분', '알레르기유발물질']):
                continue
            if line in matches and _allergen_list(line['text']):
                return 'CONTAINS'
            bottom = max(p[1] for p in line['polygon'])
            heading_top = min(p[1] for p in line['polygon'])
            heading_left = min(p[0] for p in line['polygon'])
            heading_right = max(p[0] for p in line['polygon'])
            match_bottom = max(p[1] for p in match['polygon'])
            same_row = abs((top + match_bottom - heading_top - bottom) / 2) <= 20 and heading_right - 5 <= left <= heading_right + 450
            below_heading = -12 <= top - bottom <= 100 and abs(left - heading_left) < 300
            if same_row or below_heading:
                return 'CONTAINS'
    return None


def _sugar_number(text: str) -> float | None:
    match = re.search(r'당류\s*([\d.,]+)\s*g', text, re.I)
    if not match:
        return None
    # Ambiguous OCR punctuation must abstain, rather than turn 1,0 into 10.
    token = match.group(1)
    if not re.fullmatch(r'\d+(?:\.\d+)?', token):
        return None
    return float(token)


def common_variant_declarations(lines: list[dict], image_id: str) -> tuple[list[dict],list[dict]]:
    """Confirm only the intersection of complete, explicit per-variant lists."""
    groups={}
    for line in lines:groups.setdefault(line.get('pass_id','full'),[]).append(line)
    candidates=[];all_labels=set()
    for group in groups.values():
        headings=[x for x in group if x['confidence']>=.7 and any(t in normalize(x['text']) for t in ['알러지성분','알레르기성분','알레르기유발물질'])]
        for heading in headings:
            hx=min(p[0] for p in heading['polygon']);hy=min(p[1] for p in heading['polygon']);rows=[]
            for line in reading_order(group):
                x=min(p[0] for p in line['polygon']);y=min(p[1] for p in line['polygon'])
                if y-hy< -12 or not 0<=x-hx<460:continue
                match=re.fullmatch(r'\s*([^:：]{1,24})\s*[:：]\s*(.+)',line['text'])
                if match:
                    label=normalize(match[1]);all_labels.add(label);rows.append((label,match[2],line))
            if rows:candidates.append(rows)
    if len(all_labels)<2:return [],[]
    for rows in candidates:
        parsed={};valid=True
        for label,body,line in rows:
            if line['confidence']<.85 or re.search(r'없|않|미함유|무첨가|불포함',body):valid=False;break
            match=re.fullmatch(r'(.+?)\s*(혼입\s*가능|함유)\s*',body)
            if not match:valid=False;break
            tokens=[canonical_allergen(x.strip()) for x in re.sub(r'\([^)]*\)','',match[1]).split(',')]
            if not tokens or any(x not in set(ALLERGENS)|{'아황산류'} for x in tokens):valid=False;break
            kind='MAY_CONTAIN' if '혼입' in match[2] else 'CONTAINS';facts={(t,kind) for t in tokens}
            if label in parsed and parsed[label][0]!=facts:valid=False;break
            parsed[label]=(facts,line)
        if not valid or set(parsed)!=all_labels:continue
        shared=set.intersection(*(x[0] for x in parsed.values()))
        support=[x[1] for x in parsed.values()];labels=[x[0] for x in rows]
        facts=[{'allergen':a,'kind':kind,'source_kind':'variant_common','variant_labels':labels} for a,kind in sorted(shared)]
        evidence=[{'field':'allergen','value':a,'kind':kind,'status':'OCR_SUPPORTED','support_method':'common_variant_declarations',
                   'source_kind':'variant_common','variant_labels':labels,'quote':' / '.join(x['text'] for x in support),
                   'image_id':image_id,'lines':support} for a,kind in sorted(shared)]
        return facts,evidence
    return [],[]


def check_observation(observation: dict, ocr: dict, image_id: str) -> dict:
    lines = reading_order([*ocr['lines'],*ocr.get('detail_lines',[]),*ocr.get('allergen_lines',[])])
    # Multiple decorative packages alone are not conflicting label statements.
    # Require explicit per-variant separators in the observed allergen region.
    allergen_region = []
    headings = [line for line in lines if any(x in normalize(line['text']) for x in ['알러지성분', '알레르기성분', '알레르기유발물질'])]
    for heading in headings:
        y = min(p[1] for p in heading['polygon'])
        x = min(p[0] for p in heading['polygon'])
        allergen_region.extend(line['text'] for line in lines if -20 <= min(p[1] for p in line['polygon']) - y < 160 and abs(min(p[0] for p in line['polygon']) - x) < 460)
    explicit_variants = len(set(re.findall(r'[^\s,:：]{2,15}\s*[:：]', ' '.join(allergen_region)))) >= 2
    ambiguous = bool(observation.get('variant_ambiguous') and explicit_variants)
    evidence = []
    values = {}
    for field in ['product_name', 'net_quantity', 'ingredients']:
        item = observation[field]
        matches = match_quote(item.get('evidence_text'), lines)
        status = 'OCR_SUPPORTED' if item['status'] == 'visible' and matches and normalize(item['value']) in normalize(item['evidence_text']) else 'UNSUPPORTED'
        if field=='ingredients' and any(has_negative_declaration(item.get(key) or '') for key in ['value','evidence_text']):
            status='CONFLICT'
        values[field] = item['value'] if status == 'OCR_SUPPORTED' else None
        if item['status'] == 'visible':
            evidence.append({'field': field, 'value': item['value'], 'status': status,
                             'quote': item['evidence_text'], 'image_id': image_id,
                             'lines': matches})
    allergens = []
    for item in observation['allergen_declarations']:
        matches = match_quote(item['evidence_text'], lines, allow_short=True)
        quote=item['evidence_text']
        method='exact_quote'
        if not matches:
            matches=_nearby_declaration(item,lines);method='nearby_ocr_context'
        if not matches:
            matches,ocr_quote=_list_declaration(item,lines);method='ocr_list_context'
            if matches:quote=ocr_quote
        context = ' '.join(line['text'] for line in matches)
        actual_kind = _kind(context, matches, lines) if matches else None
        material = canonical_allergen(item['allergen'])
        # Never add a material that is absent from the quoted OCR evidence.
        present = _material_present(material,context)
        status = 'OCR_SUPPORTED' if matches and actual_kind == item['kind'] and present else ('CONFLICT' if matches else 'UNSUPPORTED')
        if any(a==material and invalid_ratio(context,t) for t,a in found_terms(context)):status='CONFLICT'
        if ambiguous:
            status = 'CONFLICT'
        record = {'field': 'allergen', 'value': material, 'kind': item['kind'], 'status': status,
                  'support_method':method,
                  'quote': quote, 'image_id': image_id, 'lines': matches}
        if method=='ocr_list_context':record['model_quote']=item['evidence_text']
        evidence.append(record)
        if status == 'OCR_SUPPORTED':
            allergens.append({'allergen': material, 'kind': actual_kind})
    # Keep negative rows as layout barriers. Removing them first could join
    # the rows above/below into a fabricated wrapped ingredient or percentage.
    ingredient_lines=reading_order([*lines,*ocr.get('ingredient_lines',[])])
    # Legacy whole-paragraph extraction and explicit ingredient mentions bypass
    # _kind, so they need the same negative guard before component promotion.
    ingredient_observation={**observation,'ingredient_mentions':[
        item for item in observation.get('ingredient_mentions',[])
        if not has_negative_declaration(item['evidence_text']) and not has_negative_declaration(item['ingredient_text'])]}
    if any(has_negative_declaration(observation['ingredients'].get(key) or '') for key in ['value','evidence_text']):
        ingredient_observation['ingredients']={'status':'not_visible','value':None,'evidence_text':None}
    ingredient_facts,ingredient_evidence=supported_ingredients(ingredient_observation,ingredient_lines,image_id)
    conflicting={r['allergen'] for r in ingredient_facts if any(a['allergen']==r['allergen'] and a['kind']=='MAY_CONTAIN' for a in allergens)}
    for record in evidence:
        if record['field']=='allergen' and record['value'] in conflicting:record['status']='CONFLICT'
    for record in ingredient_evidence:
        if ambiguous or observation.get('identity_conflict') or record['value'] in conflicting:record['status']='CONFLICT'
        evidence.append(record)
    allergens=[a for a in allergens if a['allergen'] not in conflicting]
    if not ambiguous and not observation.get('identity_conflict'):
        for fact in ingredient_facts:
            if fact['allergen'] not in conflicting and not any(a['allergen']==fact['allergen'] and a['kind']=='CONTAINS' for a in allergens):allergens.append(fact)
    if ambiguous and not observation.get('identity_conflict'):
        common,common_evidence=common_variant_declarations(lines,image_id)
        allergens.extend(common);evidence.extend(common_evidence)
    sugar = None
    item = observation['sugar']
    if item['status'] == 'visible':
        matches = match_quote(item['evidence_text'], lines)
        context = ' '.join(line['text'] for line in matches)
        number = _sugar_number(context)
        basis_lines=match_quote(item['basis'], lines)
        compact_exact=lambda value:re.sub(r'\s','',unicodedata.normalize('NFKC',value)).lower()
        basis_supported = bool(basis_lines and compact_exact(item['basis']) in compact_exact(' '.join(x['text'] for x in basis_lines)))
        valid = bool(number is not None and abs(number - item['value_g']) < .001 and basis_supported)
        conflict=False
        if valid:
            for line in lines:
                alternate=_sugar_number(line['text'])
                if alternate is None or line['confidence']<.85:continue
                if abs(alternate-item['value_g'])<.001:continue
                a=line['polygon'];ax0=min(p[0] for p in a);ax1=max(p[0] for p in a);ay0=min(p[1] for p in a);ay1=max(p[1] for p in a)
                for match in matches:
                    b=match['polygon'];bx0=min(p[0] for p in b);bx1=max(p[0] for p in b);by0=min(p[1] for p in b);by1=max(p[1] for p in b)
                    intersection=max(0,min(ax1,bx1)-max(ax0,bx0))*max(0,min(ay1,by1)-max(ay0,by0))
                    if intersection/max(1,min((ax1-ax0)*(ay1-ay0),(bx1-bx0)*(by1-by0)))>.5:conflict=True
            if conflict:valid=False
        evidence.append({'field': 'sugar', 'value': item['value_g'], 'basis': item['basis'],
                         'status': 'OCR_SUPPORTED' if valid else ('CONFLICT' if conflict else 'UNSUPPORTED'),
                         'quote': item['evidence_text'], 'image_id': image_id, 'lines': matches})
        if valid:
            sugar = {'value_g': item['value_g'], 'basis': item['basis']}
    return {'image_id': image_id, 'values': values, 'allergens': allergens, 'sugar': sugar,
            'evidence': evidence, 'coverage_complete': False,
            'variant_ambiguous': ambiguous,
            'model_variant_flag': observation.get('variant_ambiguous', False),
            'identity_conflict': observation.get('identity_conflict', False),
            'ambiguity_note': observation.get('ambiguity_note'),
            'coverage_note': '현재 입력만으로 전체 원재료·주의문구가 빠짐없이 촬영됐다고 확정하지 않습니다.'}


def verify_with_rule_support(observation: dict, ocr: dict, image_id: str) -> dict:
    """Preserve missing, independently rule-verified facts from this same OCR."""
    from .ocr_rules import extract_ocr_observation, VERSION
    result=check_observation(observation,ocr,image_id)
    rule_observation=extract_ocr_observation(ocr).model_dump()
    rules=check_observation(rule_observation,ocr,image_id)
    support={'source':'ocr_rules_supplement','version':VERSION,'allergens':[],'sugar':False}
    result['rule_support']=support
    for flag in ('variant_ambiguous','identity_conflict'):
        if observation.get(flag) or rule_observation.get(flag) or result.get(flag) or rules.get(flag):
            support['blocked_reason']=flag
            return result
    for field in ('product_name','net_quantity'):
        first=result['values'].get(field);second=rules['values'].get(field)
        if first and second and normalize(first)!=normalize(second):
            support['blocked_reason']=field+'_conflict'
            return result
    known={(item['allergen'],item['kind']) for item in result['allergens']}
    added_facts=set()
    for item in rules['allergens']:
        key=(item['allergen'],item['kind'])
        if key not in known:
            result['allergens'].append({**item,'extraction_source':'ocr_rules_supplement'})
            known.add(key);added_facts.add(key)
            if item['allergen'] not in support['allergens']:support['allergens'].append(item['allergen'])
    if result['sugar'] is None and rules['sugar'] is not None:
        result['sugar']=dict(rules['sugar']);support['sugar']=True
        if not result['values'].get('net_quantity') and rules['values'].get('net_quantity'):
            result['values']['net_quantity']=rules['values']['net_quantity']
            support['quantity_for_sugar']=True
    for record in rules['evidence']:
        added=(record['field']=='allergen' and (record.get('value'),record.get('kind')) in added_facts
               or record['field']=='sugar' and support['sugar']
               or record['field']=='net_quantity' and support.get('quantity_for_sugar'))
        if added and record['status']=='OCR_SUPPORTED':
            result['evidence'].append({**record,'extraction_source':'ocr_rules_supplement','rule_extraction_version':VERSION})
    return result

