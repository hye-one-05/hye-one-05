"""Local review, with opt-in assistance kept distinct from human confirmation."""
import json,subprocess,sys,threading
from fastapi import APIRouter,HTTPException
from fastapi.responses import FileResponse
from . import verification as v
from .config import ROOT
from . import verification_assist as assist

router=APIRouter()
_rescore_lock=threading.Lock()

def ai_evaluation():
    for category in ['allergen_recovery_v1','assistant_visual_review']:
        base=(v.ROOT/'experiments'/category).resolve()
        try:
            pointer=json.loads((base/'latest.json').read_text(encoding='utf-8'));directory=(v.ROOT/pointer['directory']).resolve()
            if not directory.is_relative_to(base):continue
            result=json.loads((directory/'metrics.json').read_text(encoding='utf-8'))
            if result.get('reference_type')!='AI_assistant_visual_review_nonblind':continue
            replay=result.get('evaluation_type')=='cached_response_reprocessing'
            return {'ai_reviewed_products':result['ai_reviewed_products'],'human_reviewed_products':0,'independent_test':False,
                'methods':result['comparison']['methods'],'previous_methods':result.get('before_comparison',{}).get('methods'),
                'new_gemini_calls':result['new_gemini_calls'],'cached_response_reprocessing':replay,
                'scope':('저장된 모델 응답에 보완한 로컬 OCR·규칙을 적용한 재검사입니다. ' if replay else '')+
                    'AI가 사진을 직접 대조한 개발용 평가입니다. 사람의 독립 검수나 실물 사용 검증은 아닙니다.'}
        except (OSError,ValueError,KeyError,TypeError):continue
    return None

@router.get('/api/verification/ai-evaluation')
def ai_result():return ai_evaluation() or {'ai_reviewed_products':0,'methods':None}

@router.get('/verification')
def page():return FileResponse(ROOT/'web/verification.html',headers={'Cache-Control':'no-store'})

@router.get('/api/verification')
def manifest():
    rows=[]
    for row in v.protocol()['samples']:
        try:v.image_path(row['id']);available=True
        except (OSError,ValueError):available=False
        review=v.current(row['id'])
        rows.append({k:row[k] for k in ['id','name','source_url','source_type','image_sha256']}|{'image_available':available,'review':review,'draft':assist.draft(row['id']),'assistance_exposed':bool(assist.exposure(row['id']))})
    physical=v.LOCAL/'verification/service_v1/physical'
    ai=ai_evaluation()
    return {'samples':rows,'physical_records':len(list(physical.glob('*.json'))) if physical.exists() else 0,'ai_reviewed_products':ai['ai_reviewed_products'] if ai else 0,
            'scope':'기존 공개 자료 10종의 사람 검수입니다. 임시 답안은 쉬운 검수를 선택할 때만 표시하며 직접 확인 전에는 정답으로 저장하지 않습니다.'}

@router.post('/api/verification/assistance/{sid}')
def assistance(sid:str):
    try:return assist.begin(sid)
    except (OSError,ValueError) as error:raise HTTPException(400,str(error)) from None

@router.put('/api/verification/draft/{sid}')
def input_draft(sid:str,value:assist.InputDraft):
    try:return assist.save_draft(sid,value)
    except ValueError as error:raise HTTPException(409,str(error)) from None

@router.post('/api/verification/rescore')
def rescore():
    if not _rescore_lock.acquire(blocking=False):raise HTTPException(409,'이미 재평가 중입니다. 잠시 기다려 주세요.')
    try:
        result=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'scripts/rescore_service_offline.py'),'--store',str(v.LOCAL)],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=='win32' else 0)
        if result.returncode:raise HTTPException(500,'재평가에 실패했습니다. 저장한 검수본은 유지됩니다.')
        return json.loads(result.stdout)
    except (ValueError,subprocess.TimeoutExpired):raise HTTPException(500,'재평가 응답을 확인하지 못했습니다. 저장본은 유지됩니다.') from None
    finally:_rescore_lock.release()

@router.get('/api/verification/image/{sid}')
def image(sid:str):
    try:path=v.image_path(sid)
    except FileNotFoundError:raise HTTPException(404,'이 환경에는 원본 사진이 없습니다.') from None
    except ValueError as error:raise HTTPException(400,str(error)) from None
    return FileResponse(path,headers={'Cache-Control':'no-store'})

@router.put('/api/verification/reference/{sid}')
def review(sid:str,value:v.HumanReview):
    try:return v.save_review(sid,value)
    except FileNotFoundError:raise HTTPException(404,'검수 사진이 없습니다.') from None
    except ValueError as error:raise HTTPException(409,str(error)) from None

@router.post('/api/verification/physical')
def physical(value:v.PhysicalCheck):
    return {'id':v.save_physical(value),'saved':True}
