"""Local EYES web server. API keys stay in server-side credential storage."""
from pathlib import Path
import json
import logging
import sys
import threading
import time
import uuid
import hashlib
import re
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))

from eyes.budget import BudgetError, summary
from eyes.config import ALLERGENS, MAX_UPLOAD_BYTES
from eyes.config import api_mode,PaidApiDisabledError,FREE_DAILY_CALL_LIMIT
from eyes.config import MODEL
from eyes.credentials import CredentialError
from eyes.gemini import GeminiError
from eyes.imaging import prepare_image
from eyes.personalization import Profile
from eyes.shopping import analyze, describe_facts
from eyes import product_db
from eyes import accounts
from eyes.analysis_progress import ProgressStore, tracking, RequestConflict, CapacityError
from eyes.config import offline_demo
from eyes.runtime import build_fingerprint
from eyes.privacy import retention_scope
from eyes.front_vision import request_scope as front_vision_scope
from eyes import admin_store
from eyes import public_demo
from eyes.processing_provenance import vlm_processing
BUILD_ID=build_fingerprint()

app = FastAPI(title='EYES', docs_url=None, redoc_url=None)
from eyes.verification_web import router as verification_router
app.include_router(verification_router)
from eyes.admin_api import router as admin_router
app.include_router(admin_router)
app.mount('/static', StaticFiles(directory=ROOT / 'web'), name='static')
app.mount('/branding', StaticFiles(directory=ROOT / 'assets/branding'), name='branding')
_sessions: dict[str, dict] = {}
_session_lock = threading.Lock()
_ended_guests:dict[str,float]={}
_camera_check_lock = threading.Lock()
_camera_checked_at = 0.0
analysis_progress = ProgressStore()


@app.middleware('http')
async def local_origin_only(request: Request, call_next):
    origin = request.headers.get('origin')
    if request.method in {'POST','PUT','PATCH','DELETE'} and ((origin and origin.rstrip('/') != str(request.base_url).rstrip('/')) or request.headers.get('sec-fetch-site')=='cross-site'):
        return JSONResponse({'detail': '다른 웹사이트에서의 요청은 허용하지 않습니다.'}, status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request,error):
    if request.url.path=='/api/account/profile':
        return JSONResponse({'detail':'프로필 값을 확인해 주세요. 알레르기는 10개, 기피 성분은 5개, 당류 기준은 0~100그램입니다.'},status_code=422)
    if request.url.path.startswith('/api/account/'):
        return JSONResponse({'detail':'입력 내용을 확인해 주세요. 아이디 3~24자, 비밀번호 10~128자, 이름 1~24자입니다.'},status_code=422)
    return await request_validation_exception_handler(request,error)


def account_context(request):return accounts.get_session(request.cookies.get(accounts.COOKIE_NAME))


def analysis_owner(request):
    context=account_context(request)
    if context:return context['session_id']
    token=request.headers.get('X-Eyes-Guest','')
    if re.fullmatch(r'[a-f0-9]{32}',token):return 'guest:'+token
    return None


def forget_owner(owner):
    if owner:
        analysis_progress.forget_owner(owner)
        with _session_lock:
            for key in [key for key,value in _sessions.items() if value.get('owner')==owner]:del _sessions[key]


def end_account_session(request):
    context=account_context(request)
    if context:forget_owner(context['session_id'])
    accounts.logout(request.cookies.get(accounts.COOKIE_NAME))


@app.exception_handler(accounts.AccountError)
async def account_error(request,error):return JSONResponse({'detail':str(error)},status_code=error.status)


@app.get('/api/account/me')
def account_me(request:Request):
    context=account_context(request)
    return {'user':context['user'] if context else None}


def authenticated_response(request,user,token):
    end_account_session(request)
    response=JSONResponse({'user':user})
    response.set_cookie(accounts.COOKIE_NAME,token,max_age=accounts.SESSION_TTL,httponly=True,samesite='lax',secure=request.url.scheme=='https',path='/')
    return response


@app.post('/api/account/register')
def account_register(payload:accounts.RegisterPayload,request:Request):
    user,token=accounts.register(payload,request.client.host if request.client else 'local')
    return authenticated_response(request,user,token)


@app.post('/api/account/login')
def account_login(payload:accounts.LoginPayload,request:Request):
    user,token=accounts.login(payload,request.client.host if request.client else 'local')
    return authenticated_response(request,user,token)


@app.post('/api/account/logout')
def account_logout(request:Request):
    end_account_session(request);response=JSONResponse({'user':None})
    response.delete_cookie(accounts.COOKIE_NAME,path='/');return response


@app.put('/api/account/profile')
def account_profile(payload:accounts.ProfilePayload,request:Request):
    context=account_context(request)
    if not context:raise accounts.AccountError('로그인이 만료됐어요. 다시 로그인해 주세요.',401)
    if context['user']['id']!=payload.account_id:raise accounts.AccountError('계정이 변경됐어요. 다시 확인해 주세요.',409)
    return {'user':accounts.update_profile(context['user']['id'],payload.display_name,payload.preferences)}


@app.get('/')
def index():
    return FileResponse(ROOT / 'web/welcome.html')


@app.get('/shop')
def shop():return FileResponse(ROOT/'web/index.html')


@app.get('/admin')
def admin_page():return FileResponse(ROOT/'web/admin.html')


@app.post('/api/guest/end')
def end_guest(request:Request):
    token=request.headers.get('X-Eyes-Guest','')
    owner='guest:'+token if re.fullmatch(r'[a-f0-9]{32}',token) else None
    if owner:
        forget_owner(owner)
        with _session_lock:
            now=time.time()
            for key in [k for k,t in _ended_guests.items() if now-t>3600]:del _ended_guests[key]
            if len(_ended_guests)>=512:del _ended_guests[next(iter(_ended_guests))]
            _ended_guests[owner]=now
    return {'ended':True}


@app.get('/api/health')
def health():
    mode=api_mode()
    try:count=len(product_db.load_products())
    except (OSError,ValueError,TypeError):count=0
    return {'status': 'ok', 'mode': 'local', 'build_id':BUILD_ID,'offline_demo':offline_demo(),'allergens': ALLERGENS, 'budget': summary(),'api_mode':mode,'external_ai_enabled':mode=='free','paid_api_enabled':False,'free_daily_call_limit':FREE_DAILY_CALL_LIMIT,'product_lookup':'local_catalog_first','catalog_products':count,'haccp_live_enabled':False,'privacy_mode':'guest_memory_only_v1','entry_flow':'choice_profile_camera_v1','admin_enabled':True,
            'public_demo_samples':len(public_demo.samples()),'ocr_ready':public_demo.ocr_status()['ready']}


@app.get('/api/products')
def products():
    try:return [{'id':p.id,'name':p.name,'brand':p.brand,'quantity':p.quantity,'country':p.country,'fresh':product_db.fresh(p),
                 'barcodes':p.barcodes,'food_type':p.food_type,'catalog_group':p.catalog_group,'match_policy':p.match_policy,
                 'review_method':p.review_method,'label_verification_required':p.require_label_verification,
                 'source':p.source.model_dump(mode='json')} for p in product_db.load_products()]
    except (OSError,ValueError,TypeError):raise HTTPException(503,'상품 DB를 읽지 못했습니다.') from None


def catalog():
    rows=[]
    for name in ['catalog.json','label_catalog.json','product_db_demos.json','front_auto_demos.json']:
        path=ROOT/'data/manifests'/name
        if path.exists():rows.extend(json.loads(path.read_text(encoding='utf-8')))
    return rows


def get_sample(sample_id: str):
    return next((row for row in catalog() if row['id'] == sample_id and row['split'] == 'development'), None)


@app.get('/api/samples')
def samples():
    return public_demo.samples()+[{'id': row['id'], 'name': row['name'], 'source_type': row['source_type'],
             'source_url': row['source_url'],'default_view':row.get('default_view','partial')} for row in catalog() if row['split'] == 'development'
            and all((ROOT / row[key]).is_file() for key in ['image_path','partial_image_path'])]


@app.get('/api/samples/{sample_id}/image')
def sample_image(sample_id: str, view: str = 'partial'):
    if public_demo.is_sample(sample_id):
        if view not in {'partial','full'}:raise HTTPException(404,'지원하지 않는 예시 보기입니다.')
        try:preview=public_demo.card(sample_id)
        except (OSError,ValueError):raise HTTPException(404,'저장 예시 설명 카드를 찾지 못했습니다.') from None
        return Response(preview,media_type='image/svg+xml',headers={'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'"})
    row = get_sample(sample_id)
    if not row or view not in {'partial', 'full'}:
        raise HTTPException(404, '데모 이미지를 찾지 못했습니다.')
    path=ROOT / row['partial_image_path' if view == 'partial' else 'image_path']
    if not path.is_file():raise HTTPException(404,'이 환경에는 데모 이미지가 없습니다. 직접 사진을 올려 주세요.')
    return FileResponse(path)


def retrieve_session(analysis_id: str | None, owner=None):
    if not analysis_id:
        return None
    with _session_lock:
        session = _sessions.get(analysis_id)
    if not session or time.time() - session['at'] > (900 if not owner or owner.startswith('guest:') else 3600) or session.get('owner')!=owner:
        raise HTTPException(404, '이전 분석이 만료됐습니다. 새 분석을 시작해 주세요.')
    return session


def remember_session(analysis_id: str, facts: list[dict], images: list[bytes], notice: str | None = None, owner=None):
    with _session_lock:
        if owner in _ended_guests:return
        for expired in [key for key,value in _sessions.items() if time.time()-value['at']>3600]:
            del _sessions[expired]
        if len(_sessions)>=100:del _sessions[next(iter(_sessions))]
        _sessions[analysis_id]={'facts':facts,'images':images,'at':time.time(),'notice':notice,'owner':owner}


def analysis_response(result,facts,*,reused=False):
    # Derive only from server-held facts; request fields and display defaults
    # cannot claim that a model ran or that an ingredient was verified.
    active=facts[-1:] if result.get('label_only') or result.get('merge_blocked') else facts
    result['vlm_processing']=vlm_processing(active,reused=reused)
    return result


def run_analysis(data: bytes, profile: Profile, previous_id: str | None, owner=None, replace_additional=False, front_mode='full'):
    started=time.perf_counter()
    try:
        with _session_lock:
            if owner in _ended_guests:raise HTTPException(410,'이번 비로그인 이용이 종료됐습니다. 첫 화면에서 다시 시작해 주세요.')
        with retention_scope(bool(owner and not owner.startswith('guest:'))):
            result=_perform_analysis(data,profile,previous_id,owner,replace_additional,front_mode)
        try:admin_store.record_analysis('complete',result.get('source_mode','label'),time.perf_counter()-started)
        except Exception:pass
        return result
    except Exception:
        try:admin_store.record_analysis('failed','unavailable',time.perf_counter()-started)
        except Exception:pass
        raise


def _perform_analysis(data: bytes, profile: Profile, previous_id: str | None, owner=None, replace_additional=False, front_mode='full'):
    previous = retrieve_session(previous_id,owner)
    replay_previous=bool(previous and public_demo.is_replay(previous['facts']))
    if replay_previous:previous=None
    if previous and len(previous['facts']) >= 2:
        if not replace_additional:raise HTTPException(400, '추가 사진은 한 장까지입니다. 표시 다시 촬영을 이용해 주세요.')
        previous={**previous,'facts':previous['facts'][:1],'images':previous['images'][:1]}
    try:
        if public_demo.ocr_status()['missing_modules']:
            prepare_image(data)
            raise HTTPException(503,'새 사진 분석은 OCR 설치가 필요해요. Windows에서는 setup.ps1을 실행한 뒤 다시 시작해 주세요. 지금은 저장 분석 재생으로 체험할 수 있어요.')
        result, facts = analyze(data, profile, previous['facts'] if previous else None,front_mode=front_mode)
        notice='저장 예시와 정보를 합치지 않고 이번 새 사진만 분석했습니다.' if replay_previous else None
        if notice:
            result['speech']=notice+' '+result['speech']
            result['source_scope_note']=notice+' '+result.get('source_scope_note','')
        normalized, _ = prepare_image(data)
        images = [normalized] if result.get('front_retake') else (previous['images'] if previous else []) + [normalized]
        remember_session(result['analysis_id'],facts,images,notice=notice,owner=owner)
        result['budget'] = summary()
        return analysis_response(result,facts)
    except HTTPException:
        raise
    except PaidApiDisabledError as error:
        raise HTTPException(403,str(error)) from None
    except BudgetError as error:
        raise HTTPException(429, str(error)) from None
    except CredentialError:
        raise HTTPException(503, 'API 키 설정을 확인해 주세요.') from None
    except GeminiError as error:
        message = '모델 연결에 실패했습니다. 잠시 후 다시 시도해 주세요.'
        if error.status_code in {401, 403}:
            message = 'API 키의 사용 권한을 확인해 주세요.'
        elif error.status_code == 429:
            message = '무료 모델 사용 한도에 도달했습니다. 유료 전환 없이 중지했어요. 저장된 예시를 이용하거나 나중에 다시 시도해 주세요.'
        elif error.status_code == 503:
            message = '모델 서버가 혼잡합니다. 잠시 후 같은 사진으로 다시 시도해 주세요.'
        raise HTTPException(503, message) from None
    except (ValueError, ValidationError) as error:
        message = str(error) if not isinstance(error, ValidationError) else '모델 응답 형식을 확인하지 못했습니다. 다시 시도해 주세요.'
        raise HTTPException(400, message[:200]) from None
    except Exception:
        logging.getLogger('eyes').error('Analysis failed; no request body or credentials logged.')
        raise HTTPException(500, '사진을 분석하지 못했습니다. 새 분석으로 다시 시도해 주세요.') from None


@app.post('/api/analyze')
async def analyze_upload(request:Request,image: UploadFile = File(...), profile: str = Form(...), previous_id: str | None = Form(None), replace_additional: bool = Form(False), request_id: str | None = Form(None,pattern=r'^[a-f0-9]{32}$'), visual_front: bool = Form(False), front_mode: Literal['quick','full'] = Form('full')):
    data = await image.read(MAX_UPLOAD_BYTES + 1)
    try:
        selected = Profile.model_validate_json(profile)
    except ValidationError:
        raise HTTPException(400, '확인 항목을 다시 선택해 주세요.') from None
    # Keep the event loop responsive during CPU OCR and a network request.
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(run_tracked_analysis,request_id,data,selected,previous_id,analysis_owner(request),replace_additional,visual_front=visual_front,front_mode=front_mode)


def run_tracked_analysis(request_id,data,selected,previous_id,owner,replace_additional=False,*,result_extra=None,visual_front=False,front_mode='full',request_context=None):
    if not request_id:
        with front_vision_scope(visual_front):
            result=run_analysis(data,selected,previous_id,owner,replace_additional,front_mode)
        if result_extra:result.update(result_extra)
        return result
    fingerprint=hashlib.sha256(data+json.dumps([selected.model_dump(),previous_id,replace_additional,result_extra,visual_front,front_mode,request_context],sort_keys=True).encode()).hexdigest()
    try:created=analysis_progress.begin(request_id,owner,fingerprint)
    except KeyError:raise HTTPException(404,'이 분석 요청을 찾지 못했습니다.') from None
    except RequestConflict as error:raise HTTPException(409,str(error)) from None
    except CapacityError as error:raise HTTPException(429,str(error)) from None
    if not created:
        record=analysis_progress.get(request_id,owner)
        if record['state']=='complete':return record['result']
        if record['state']=='failed':raise HTTPException(record['status_code'],record['error'])
        raise HTTPException(409,'이미 분석 중인 요청입니다. 새 분석 없이 진행 상태를 확인해 주세요.')
    try:
        with tracking(lambda phase:analysis_progress.update(request_id,created,phase)):
            with front_vision_scope(visual_front):
                result=run_analysis(data,selected,previous_id,owner,replace_additional,front_mode)
        if result_extra:result.update(result_extra)
        analysis_progress.finish(request_id,created,result=result)
        return result
    except HTTPException as error:
        analysis_progress.finish(request_id,created,error=error.detail,status_code=error.status_code)
        raise
    except Exception:
        message='분석을 완료하지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.'
        analysis_progress.finish(request_id,created,error=message,status_code=500)
        raise HTTPException(500,message) from None


@app.get('/api/analysis-progress/{request_id}')
def get_analysis_progress(request_id:str,request:Request):
    try:return analysis_progress.get(request_id,analysis_owner(request))
    except KeyError:raise HTTPException(404,'이 분석 요청이 만료됐거나 서버가 다시 시작됐습니다.') from None


def check_camera_frame(data, additional):
    global _camera_checked_at
    if not public_demo.ocr_status()['ready']:
        return {'code':'unavailable','ready':False,'message':'실시간 촬영 확인은 OCR 준비 후 사용할 수 있어요. 지금은 저장 분석 재생을 이용해 주세요.'}
    if not _camera_check_lock.acquire(blocking=False):
        return {'code':'busy','ready':False,'message':'글자를 확인하고 있어요. 잠시 고정해 주세요.'}
    try:
        now=time.monotonic()
        if now-_camera_checked_at<6:return {'code':'waiting','ready':False,'message':'잠시 고정하면 글자를 다시 확인해요.'}
        _camera_checked_at=now
        from eyes.camera_guidance import inspect_frame
        return inspect_frame(data,additional)
    except (ValueError,OSError):
        raise HTTPException(400,'촬영 화면을 읽지 못했습니다. 다시 비춰 주세요.') from None
    except Exception:
        return {'code':'unavailable','ready':False,'message':'실시간 글자 확인을 사용할 수 없어요. 상품을 고정하고 직접 촬영해 주세요.'}
    finally:_camera_check_lock.release()


@app.post('/api/camera-check')
async def camera_check(image:UploadFile=File(...),additional:bool=Form(False)):
    data=await image.read(750_001)
    if len(data)>750_000:raise HTTPException(413,'촬영 안내용 화면이 너무 큽니다.')
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(check_camera_frame,data,additional)


class SampleRequest(BaseModel):
    sample_id: str
    view: str = 'partial'
    profile: Profile
    previous_id: str | None = None
    request_id: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')


@app.post('/api/analyze-sample')
def analyze_sample(request: SampleRequest,http:Request):
    if public_demo.is_sample(request.sample_id):
        if request.view not in {'partial','full'}:raise HTTPException(404,'지원하지 않는 예시 보기입니다.')
        return run_public_demo(request,analysis_owner(http))
    row = get_sample(request.sample_id)
    if not row or request.view not in {'partial', 'full'}:
        raise HTTPException(404, '데모 이미지를 찾지 못했습니다.')
    path = ROOT / row['partial_image_path' if request.view == 'partial' else 'image_path']
    if not path.is_file():raise HTTPException(404,'이 환경에는 데모 이미지가 없습니다. 직접 사진을 올려 주세요.')
    source={'type':row['source_type'],'url':row['source_url'],
            'note':'HACCP 공개 앞면 사진을 사용하는 개발 예시입니다. 실제 카메라 촬영 성능과 구분합니다.' if row['source_type']=='haccp_front_image' else '제조사가 공개한 상품정보/표시 이미지 데모입니다. 실제 촬영 사진과 구분합니다.'}
    result = run_tracked_analysis(request.request_id,path.read_bytes(),request.profile,request.previous_id,analysis_owner(http),result_extra={'sample_source':source})
    return result


def run_public_demo(request, owner):
    if request.previous_id:
        retrieve_session(request.previous_id,owner)
        raise HTTPException(400,'저장 예시는 기존 사진과 합치지 않습니다. 새 상품 확인에서 예시를 선택해 주세요.')
    lease=None
    if request.request_id:
        fingerprint=hashlib.sha256(json.dumps(['public-demo',request.sample_id,request.profile.model_dump()],sort_keys=True).encode()).hexdigest()
        try:lease=analysis_progress.begin(request.request_id,owner,fingerprint)
        except KeyError:raise HTTPException(404,'이 분석 요청을 찾지 못했습니다.') from None
        except RequestConflict as error:raise HTTPException(409,str(error)) from None
        except CapacityError as error:raise HTTPException(429,str(error)) from None
        if not lease:
            record=analysis_progress.get(request.request_id,owner)
            if record['state']=='complete':return record['result']
            if record['state']=='failed':raise HTTPException(record['status_code'],record['error'])
            raise HTTPException(409,'저장 예시를 불러오고 있습니다.')
    try:
        with _session_lock:
            if owner in _ended_guests:raise HTTPException(410,'이번 비로그인 이용이 종료됐습니다. 첫 화면에서 다시 시작해 주세요.')
        result,facts,preview=public_demo.replay(request.sample_id,request.profile)
        result.update(analysis_id=uuid.uuid4().hex,cache_hit=True,latency_seconds=0,budget=summary(),
                      images=public_demo.preview_images(facts))
        remember_session(result['analysis_id'],facts,[preview],owner=owner)
        result=analysis_response(result,facts,reused=True)
        if lease:analysis_progress.finish(request.request_id,lease,result=result)
        return result
    except Exception as error:
        message=error.detail if isinstance(error,HTTPException) else '저장 예시를 불러오지 못했습니다. 설치 파일을 확인해 주세요.'
        status=error.status_code if isinstance(error,HTTPException) else 500
        if lease:analysis_progress.finish(request.request_id,lease,error=message,status_code=status)
        if isinstance(error,HTTPException):raise
        raise HTTPException(status,message) from None


class RephraseRequest(BaseModel):
    analysis_id: str = Field(min_length=1)
    profile: Profile


class ConfirmProductRequest(RephraseRequest):
    product_id:str=Field(pattern=r'^[a-z0-9_-]{1,80}$')


@app.post('/api/confirm-product')
def confirm_product(request:ConfirmProductRequest,http:Request):
    previous=retrieve_session(request.analysis_id,analysis_owner(http))
    if public_demo.is_replay(previous['facts']):raise HTTPException(400,'저장 분석 재생에는 자동 인식한 상품 후보가 없습니다. 예시를 직접 선택해 주세요.')
    from eyes.shopping import confirm_front
    try:result,facts=confirm_front(previous['facts'],request.product_id,request.profile)
    except ValueError as error:raise HTTPException(400,str(error)) from None
    result.update(analysis_id=uuid.uuid4().hex,cache_hit=True,model='local-catalog',latency_seconds=0,
        images=[{'image_id':facts[0]['image_id'],'size':facts[0]['image_meta']['size']}],budget=summary())
    remember_session(result['analysis_id'],facts,previous['images'],owner=analysis_owner(http))
    return analysis_response(result,facts,reused=True)


@app.post('/api/rephrase')
def rephrase(request: RephraseRequest,http:Request):
    previous = retrieve_session(request.analysis_id,analysis_owner(http))
    replay=public_demo.is_replay(previous['facts'])
    result = public_demo.describe(previous['facts'],request.profile) if replay else describe_facts(previous['facts'], request.profile)
    if len(previous['facts'])==1 and previous['facts'][0].get('is_capture_request'):
        match=previous['facts'][0].get('catalog_lookup',{})
        result.update({key:match[key] for key in ('front_scan_mode','front_scan_deferred','front_candidate_stage') if key in match})
    if previous.get('notice'):
        result['speech']=previous['notice']+' '+result['speech']
        result['source_scope_note']=previous['notice']
    result.update(analysis_id=request.analysis_id, cache_hit=True, model=result['model'] if replay else ('local-catalog' if result.get('source_mode') in {'catalog','capture_request'} else result.get('model', previous['facts'][-1].get('model', MODEL))),
                  images=public_demo.preview_images(previous['facts']) if replay else [{'image_id': item['image_id'], 'size': item['image_meta']['size']} for item in previous['facts']],
                  latency_seconds=0, budget=summary())
    return analysis_response(result,previous['facts'],reused=True)


class RestartFromImageRequest(BaseModel):
    analysis_id: str = Field(min_length=1)
    image_index: int = Field(ge=0,le=1)
    profile: Profile
    front_mode: Literal['full'] | None = None
    request_id: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')


@app.post('/api/restart-from-image')
def restart_from_image(request: RestartFromImageRequest,http:Request):
    owner=analysis_owner(http)
    previous=retrieve_session(request.analysis_id,owner)
    if request.image_index>=len(previous['facts']) or request.image_index>=len(previous['images']):raise HTTPException(404,'선택한 사진을 찾지 못했습니다.')
    fact=previous['facts'][request.image_index]
    replay=public_demo.is_replay([fact])
    if request.front_mode=='full':
        if not request.request_id:raise HTTPException(400,'정밀검색 요청 번호가 필요합니다. 다시 시도해 주세요.')
        match=fact.get('catalog_lookup',{})
        if (replay or len(previous['facts'])!=1 or not fact.get('is_capture_request')
                or fact.get('catalog_record') or match.get('product')
                or match.get('front_scan_deferred') is not True):
            raise HTTPException(400,'추가 검색을 미룬 앞면 후보에서만 정밀검색할 수 있습니다. 새 사진을 촬영해 주세요.')
        return run_tracked_analysis(request.request_id,previous['images'][request.image_index],request.profile,None,owner,
                                    visual_front=True,front_mode='full',
                                    request_context=['restart-from-image',request.analysis_id,request.image_index])
    result=public_demo.describe([fact],request.profile) if replay else describe_facts([fact],request.profile)
    if fact.get('is_capture_request'):
        match=fact.get('catalog_lookup',{})
        result.update({key:match[key] for key in ('front_scan_mode','front_scan_deferred','front_candidate_stage') if key in match})
    notice='선택한 저장 예시만 재생한 안내입니다.' if replay else '선택한 사진 한 장만 별도로 분석한 안내입니다. 이전 사진의 정보는 합치지 않았습니다.'
    result.update(analysis_id=uuid.uuid4().hex,cache_hit=True,model=result['model'] if replay else ('local-catalog' if result.get('source_mode') in {'catalog','capture_request'} else result.get('model',fact.get('model',MODEL))),latency_seconds=0,
                  speech=notice+' '+result['speech'],source_scope_note=notice+' '+result.get('source_scope_note',''),
                  images=public_demo.preview_images([fact]) if replay else [{'image_id':fact['image_id'],'size':fact['image_meta']['size']}],budget=summary())
    remember_session(result['analysis_id'],[fact],[previous['images'][request.image_index]],notice,owner)
    return analysis_response(result,[fact],reused=True)


@app.get('/api/images/{analysis_id}/{index}')
def analyzed_image(analysis_id: str, index: int,request:Request):
    session = retrieve_session(analysis_id,analysis_owner(request))
    if index < 0 or index >= len(session['images']):
        raise HTTPException(404, '이미지를 찾지 못했습니다.')
    replay=public_demo.is_replay(session['facts'])
    return Response(session['images'][index], media_type='image/svg+xml' if replay else 'image/jpeg', headers={'Cache-Control': 'no-store',**({'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'"} if replay else {})})

