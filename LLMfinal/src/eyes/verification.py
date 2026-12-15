"""Private human review store, separate from prompts and model caches."""
import hashlib,json,threading,uuid
from datetime import datetime,timezone
from pathlib import Path
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
from .config import ROOT,LOCAL

_lock=threading.Lock()
TARGETS={'우유','땅콩','밀'}
PHYSICAL=['front_match','label_reading','retake_guidance','spoken_audio','keyboard','screen_reader']

def protocol():
    return json.loads((ROOT/'data/manifests/service_verification_v1.json').read_text(encoding='utf-8'))

def sample(sid):
    row=next((x for x in protocol()['samples'] if x['id']==sid),None)
    if not row:raise ValueError('등록된 검수 상품을 선택해 주세요.')
    return row

def image_path(sid):
    row=sample(sid);path=(ROOT/row['image_path']).resolve()
    if not path.is_relative_to(ROOT.resolve()) or not path.is_file():raise FileNotFoundError('이 환경에는 검수 이미지가 없습니다.')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=row['image_sha256']:raise ValueError('고정한 사진이 변경되었습니다. 검수를 중지합니다.')
    return path

def folder(sid):
    sample(sid)
    return LOCAL/'verification/service_v1'/sid

def current(sid):
    path=folder(sid)/'latest.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None

class AllergenReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    allergen:Literal['우유','땅콩','밀']
    decision:Literal['CONTAINS','MAY_CONTAIN','UNKNOWN','UNSCORABLE']
    quote:str=Field(default='',max_length=1000)

    @model_validator(mode='after')
    def positive_needs_quote(self):
        if self.decision in {'CONTAINS','MAY_CONTAIN'} and len(self.quote.strip())<2:
            raise ValueError('함유/혼입 판정에는 사진에 보이는 근거 문구가 필요합니다.')
        return self

class SugarReview(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    status:Literal['VERIFIED','UNKNOWN','UNSCORABLE']
    value_g:float|None=Field(default=None,ge=0)
    basis:str|None=Field(default=None,max_length=100)
    quote:str=Field(default='',max_length=1000)

    @model_validator(mode='after')
    def require_pair(self):
        if self.status=='VERIFIED':
            if self.value_g is None or not self.basis or not self.basis.strip() or not self.quote.strip():raise ValueError('당류 값·기준량·근거 문구를 함께 확인해 주세요.')
        elif self.value_g is not None or self.basis is not None:raise ValueError('미확인 당류는 숫자를 입력하지 않습니다.')
        return self

class HumanReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:str|None=None
    image_sha256:str=Field(pattern='^[a-f0-9]{64}$')
    reviewer_name:str=Field(min_length=1,max_length=40)
    prior_outputs_seen:bool
    involved_in_development:bool
    confirmed_directly:Literal[True]
    product_name:str|None=Field(default=None,max_length=100)
    net_quantity:str|None=Field(default=None,max_length=50)
    allergens:list[AllergenReview]=Field(min_length=3,max_length=3)
    sugar:SugarReview
    notes:str=Field(default='',max_length=2000)
    review_mode:Literal['manual','assisted']='manual'
    assistance_id:str|None=Field(default=None,pattern='^[a-f0-9]{32}$')
    assisted_checks:list[Literal['우유','땅콩','밀','sugar']]=Field(default_factory=list,max_length=4)

    @model_validator(mode='after')
    def check_targets(self):
        if not self.reviewer_name.strip() or {x.allergen for x in self.allergens}!=TARGETS:raise ValueError('검수자와 세 알레르기 항목을 모두 확인해 주세요.')
        if self.review_mode=='assisted' and (not self.assistance_id or set(self.assisted_checks)!=TARGETS|{'sugar'}):raise ValueError('사진과 네 항목을 직접 비교한 뒤 확인해 주세요.')
        return self

def save_review(sid,review):
    from . import verification_assist as assist
    row=sample(sid);image_path(sid)
    if review.image_sha256!=row['image_sha256']:raise ValueError('사진 버전이 다릅니다.')
    with _lock:
        previous=current(sid)
        if review.revision!=(previous or {}).get('revision'):raise ValueError('다른 창에서 수정되었습니다. 새로고침 후 다시 확인해 주세요.')
        revision=uuid.uuid4().hex
        shown=assist.exposure(sid,review.assistance_id)
        if shown and shown['image_sha256']!=row['image_sha256']:raise ValueError('임시 답안과 사진 버전이 다릅니다.')
        seen=review.prior_outputs_seen or bool(shown)
        value={**review.model_dump(),'revision':revision,'id':sid,'saved_at':datetime.now(timezone.utc).isoformat(),
               'reviewer_type':'human_self_attested','reference_scope':'same public image only; not physical packaging or absence certification',
               'prior_outputs_seen':seen,'output_blind_self_reported':not seen,
               'independent_human_self_reported':not seen and not review.involved_in_development,
               'assistance_source':shown['source'] if shown else None,'assistance_source_sha256':shown['source_sha256'] if shown else None}
        directory=folder(sid);directory.mkdir(parents=True,exist_ok=True)
        (directory/f'{revision}.json').write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
        temp=directory/'latest.tmp';temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(directory/'latest.json')
        assist.consume_draft(sid,revision)
        return value

class PhysicalCheck(BaseModel):
    model_config=ConfigDict(extra='forbid')
    reviewer_name:str=Field(min_length=1,max_length=40)
    device:str=Field(min_length=1,max_length=100)
    physical_product:str=Field(min_length=1,max_length=100)
    checks:dict[str,Literal['not_run','passed','failed','not_applicable']]
    notes:str=Field(default='',max_length=2000)
    performed_directly:Literal[True]

    @model_validator(mode='after')
    def check_items(self):
        if set(self.checks)!=set(PHYSICAL):raise ValueError('실물 확인 항목이 맞지 않습니다.')
        if not any(v in {'passed','failed'} for v in self.checks.values()):raise ValueError('직접 수행한 항목을 하나 이상 기록해 주세요.')
        return self

def save_physical(value):
    directory=LOCAL/'verification/service_v1/physical';directory.mkdir(parents=True,exist_ok=True)
    result={**value.model_dump(),'id':uuid.uuid4().hex,'saved_at':datetime.now(timezone.utc).isoformat(),'scope':'human self-report; not an automated device test'}
    (directory/(result['id']+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result['id']
