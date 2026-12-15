"""Opt-in local candidate answers and unconfirmed drafts, never human gold."""
import hashlib,json,uuid
from datetime import datetime,timezone
from typing import Any
from pydantic import BaseModel,ConfigDict,Field,model_validator
from . import verification as v

CHECKS={'우유','땅콩','밀','sugar'}
REFERENCE='data/annotations/assistant_reference_adjudication_v4.json'

def root():return v.LOCAL/'verification/service_v1'
def read(path):return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(uuid.uuid4().hex+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(path)

def suggestion(sid):
    sample=v.sample(sid);v.image_path(sid);source=v.ROOT/REFERENCE
    review=read(source)
    row=next((x for x in review['rows'] if x['id']==sid),None) if review else None
    ref=(row or {}).get('views',{}).get('full')
    if not ref or ref['image_sha256']!=sample['image_sha256']:raise ValueError('이 사진 버전의 임시 답안이 없습니다. 직접 입력해 주세요.')
    allergens=[]
    for allergen in ['우유','땅콩','밀']:
        decision=ref['allergens'].get(allergen,'UNSCORABLE')
        if not ref.get('allergen_scoreable',{}).get(allergen,True):decision='UNSCORABLE'
        quote=(ref.get('precaution_quote') if decision=='MAY_CONTAIN' else ref.get('allergen_quote')) or ''
        if decision in {'CONTAINS','MAY_CONTAIN'} and not quote:decision='UNSCORABLE'
        allergens.append({'allergen':allergen,'decision':decision,'quote':quote if decision in {'CONTAINS','MAY_CONTAIN'} else ''})
    sugar=ref.get('sugar',{});legacy=ref.get('legacy_reference',{});quote=ref.get('sugar_quote') or legacy.get('sugar',{}).get('evidence_text') or ''
    basis=sugar.get('basis_text')
    if not basis and sugar.get('basis_amount') is not None and sugar.get('basis_unit'):basis=f"{sugar['basis_amount']:g}{sugar['basis_unit']}당"
    verified=sugar.get('value_g') is not None and bool(basis and quote)
    status='VERIFIED' if verified else ('UNKNOWN' if sugar.get('value_g') is None else 'UNSCORABLE')
    if not ref.get('sugar_scoreable',True):status='UNSCORABLE'
    return {'id':sid,'image_sha256':sample['image_sha256'],'source':'assistant_reference_v4_nonblind',
        'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'notice':'AI가 작성한 임시 답안입니다. 사진과 직접 비교하고 맞는 항목만 확인해 주세요. 이 방식은 AI 답안을 참고한 검수로 기록됩니다.',
        'fields':{'product_name':legacy.get('product_name') or '', 'net_quantity':legacy.get('weight_text') or '',
            'allergens':allergens,'sugar':{'status':status,'value_g':sugar.get('value_g') if status=='VERIFIED' else None,
                'basis':basis if status=='VERIFIED' else None,'quote':quote if status=='VERIFIED' else ''}},
        'notes':ref.get('notes',[])}

def exposure(sid,token=None):
    v.sample(sid)
    if token:
        if len(token)!=32 or any(c not in '0123456789abcdef' for c in token):raise ValueError('임시 답안 확인 번호가 맞지 않습니다.')
        value=read(root()/'assistance/tokens'/f'{token}.json')
        if not value or value['id']!=sid:raise ValueError('현재 상품의 임시 답안을 불러와 주세요.')
        return value
    return read(root()/'assistance/by_sample'/f'{sid}.json')

def begin(sid):
    value=suggestion(sid);value.update(assistance_id=uuid.uuid4().hex,shown_at=datetime.now(timezone.utc).isoformat())
    with v._lock:
        write(root()/'assistance/tokens'/f"{value['assistance_id']}.json",value)
        write(root()/'assistance/by_sample'/f'{sid}.json',value)
    return value

class InputDraft(BaseModel):
    model_config=ConfigDict(extra='forbid')
    image_sha256:str=Field(pattern='^[a-f0-9]{64}$')
    reference_revision:str|None=None
    client_id:str=Field(pattern='^[a-f0-9]{32}$')
    sequence:int=Field(ge=0)
    fields:dict[str,Any]

    @model_validator(mode='after')
    def bounded_fields(self):
        allowed={'reviewer_name','prior_outputs_seen','involved_in_development','product_name','net_quantity','notes','allergens','sugar','assistance_id','review_mode'}
        if set(self.fields)-allowed or len(json.dumps(self.fields,ensure_ascii=False,allow_nan=False))>20000:raise ValueError('임시 입력 형식이 맞지 않습니다.')
        for key in allowed-{'allergens','sugar'}:
            value=self.fields.get(key)
            if value is not None and (not isinstance(value,(str,bool)) or len(str(value))>2000):raise ValueError('임시 입력 값이 맞지 않습니다.')
        allergens=self.fields.get('allergens',[])
        if not isinstance(allergens,list) or len(allergens)>3:raise ValueError('알레르기 임시 입력이 맞지 않습니다.')
        for item in allergens:
            if not isinstance(item,dict) or set(item)-{'allergen','decision','quote'} or item.get('allergen') not in v.TARGETS or item.get('decision') not in {'','CONTAINS','MAY_CONTAIN','UNKNOWN','UNSCORABLE'} or not isinstance(item.get('quote',''),str):raise ValueError('알레르기 임시 입력이 맞지 않습니다.')
        sugar=self.fields.get('sugar',{})
        if not isinstance(sugar,dict) or set(sugar)-{'status','value_g','basis','quote'}:raise ValueError('당류 임시 입력이 맞지 않습니다.')
        return self

def draft(sid):
    row=v.sample(sid);value=read(root()/'drafts'/sid/'latest.json');revision=(v.current(sid) or {}).get('revision')
    return value if value and not value.get('consumed') and value['image_sha256']==row['image_sha256'] and value['reference_revision']==revision else None

def save_draft(sid,value):
    row=v.sample(sid)
    with v._lock:
        if value.image_sha256!=row['image_sha256'] or value.reference_revision!=(v.current(sid) or {}).get('revision'):raise ValueError('저장본이 변경되었습니다. 새로고침한 뒤 다시 확인해 주세요.')
        previous=draft(sid)
        if previous and previous['client_id']==value.client_id and previous['sequence']>value.sequence:return {'saved':False,'ignored_older':True}
        data={**value.model_dump(),'kind':'unconfirmed_input_draft','saved_at':datetime.now(timezone.utc).isoformat()}
        write(root()/'drafts'/sid/'latest.json',data)
    return {'saved':True,'human_review_saved':False}

def consume_draft(sid,revision):
    # Caller holds verification._lock after committing the actual human review.
    write(root()/'drafts'/sid/'latest.json',{'consumed':True,'reference_revision':revision})
