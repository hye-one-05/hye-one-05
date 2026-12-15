"""Literal bilingual identity fields; these are never allergen/ingredient facts."""
import re,unicodedata
from functools import lru_cache

TRANSLATIONS=[(r'\bdrinking\s+yog(?:h)?urt\b','드링킹요구르트'),(r'\bstrawberry\b','딸기'),(r'\bpeach\b','복숭아'),
    (r'\boriginal\b','오리지널'),(r'\bonion\b','어니언맛'),(r'\bbanana\b','바나나'),(r'\bvanilla\b','바닐라'),
    (r'\bmango\b','망고'),(r'\bchocolate\b','초콜릿'),(r'\bapple\b','사과'),
    (r'\bdenmark\b','덴마크'),(r'\bbuttermilk\b','버터우유'),(r'\bcoconut\s+milk\b','코코넛우유'),
    (r'\bnachos?\b','나쵸'),(r'\bcheese\b','치즈맛'),(r'나초(?!코|콜릿)','나쵸')]

@lru_cache(maxsize=8192)
def canonical_text(text):
    text=unicodedata.normalize('NFKC',text)
    for pattern,replacement in TRANSLATIONS:text=re.sub(pattern,replacement,text,flags=re.I)
    return text

@lru_cache(maxsize=8192)
def normalize(text):return ''.join(c for c in canonical_text(text).casefold() if c.isalnum())

def name_components(product,lines):
    """Every named word needs its own literal or translated >=.90 OCR support."""
    words=[]
    for word in product.name.split():
        if words and re.fullmatch(r'[A-Za-z]+',word) and re.fullmatch(r'[A-Za-z ]+',words[-1]):words[-1]+=' '+word
        else:words.append(word)
    if len(words)<2 or any(len(normalize(w))<2 for w in words):return []
    proof=[]
    for word in words:
        if re.fullmatch(r'[A-Za-z ]+',word):
            pattern=r'(?<![A-Za-z])'+r'\s*'.join(re.escape(part) for part in word.split())+r'(?![A-Za-z])'
            supported=next((line for line in lines if line.get('confidence',0)>=.90 and re.search(pattern,line['text'],re.I)),None)
        else:supported=next((line for line in lines if line.get('confidence',0)>=.90 and normalize(word) in normalize(line['text'])),None)
        if supported is None:return []
        proof.append({'field':word,'quote':supported['text'],'confidence':supported['confidence'],'line_id':supported.get('id'),'method':'literal_or_bilingual_identity_word'})
    return proof
