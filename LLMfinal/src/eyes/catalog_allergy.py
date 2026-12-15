"""Literal allergy-list grammar for bulk public records; unclear prose is held."""
import re,unicodedata
from .config import ALLERGENS

ALIASES={x:x for x in ALLERGENS}|{'계란':'달걀','난류':'달걀','소고기':'쇠고기','밀가루':'밀','굴':'조개류','전복':'조개류','홍합':'조개류'}
PATTERN=re.compile('|'.join(re.escape(x) for x in sorted(ALIASES,key=len,reverse=True)))
NEGATIVE=re.compile(r'없|않|미함유|불포함|무첨가|0\s*%|free|불검출',re.I)

def mentions(text):
    # Longest alternative consumes 메밀 before 밀, and 새우 before any shorter term.
    return {ALIASES[m.group()] for m in PATTERN.finditer(unicodedata.normalize('NFKC',text))}

def parse_declarations(text):
    """Accept whole positive lists only; never infer missing allergens as absent."""
    if not text or NEGATIVE.search(text):return [],'missing_or_negative'
    value=unicodedata.normalize('NFKC',text).strip()
    if any(w in value for w in ['가능','시설','혼입','제조라인','주의','참조','참고']):return [],'complex_or_precaution'
    # Parenthetical shellfish examples are qualifiers, not separate fields.
    value=re.sub(r'조개류\((?:굴|전복|홍합|해조칼슘|포함|함유|[,ㆍ·\s]){1,80}\)','조개류',value)
    value=re.sub(r'^(?:알레르기\s*(?:유발\s*)?(?:물질|성분)?\s*[:：]?)','',value)
    value=re.sub(r'함유(?:함)?|포함','',value)
    matches=list(PATTERN.finditer(value));residual=PATTERN.sub('',value)
    if not matches or re.sub(r'[\s,，、ㆍ·/;:및와과()\[\]]','',residual):return [],'unparsed_text'
    allergens=sorted({ALIASES[m.group()] for m in matches},key=ALLERGENS.index)
    return [{'allergen':x,'kind':'CONTAINS','quote':text} for x in allergens],None
