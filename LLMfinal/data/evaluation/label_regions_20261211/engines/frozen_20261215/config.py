from pathlib import Path
import json
import hashlib
import os


class PaidApiDisabledError(RuntimeError):
    pass


def offline_demo():
    """A process-local switch can only disable external generation."""
    return os.environ.get('EYES_OFFLINE_DEMO')=='1'


def generation_unavailable_message():
    if offline_demo():
        return '오프라인 시연에서는 상품 DB와 저장된 분석만 사용해요. 이 사진의 저장된 분석이 없으면 다른 예시를 선택해 주세요.'
    return '새 AI 분석은 무료등급 확인 후 사용할 수 있어요. 지금은 저장된 상품 예시를 체험해 주세요.'


def api_mode():
    """Only a user-confirmed Free project bound to the current key can call AI.

    This is local policy, not a live query of Google's billing account. A key
    change invalidates confirmation. No paid mode or automatic tier upgrade.
    """
    if offline_demo():return 'cache'
    try:
        policy=json.loads((LOCAL/'runtime_policy.json').read_text(encoding='utf-8'))
        if policy.get('api_mode')!='free' or policy.get('free_tier_confirmed_by_user') is not True or policy.get('model')!=MODEL:return 'cache'
        from .credentials import load_gemini_api_key
        if hashlib.sha256(load_gemini_api_key().encode()).hexdigest()!=policy.get('credential_sha256'):return 'cache'
        return 'free'
    except (OSError,ValueError,TypeError,AttributeError,RuntimeError):return 'cache'


def api_generation_enabled():
    return api_mode()=='free'

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / '.local'
MODEL = 'gemini-3.1-flash-lite'
FREE_DAILY_CALL_LIMIT=20
MAX_UPLOAD_BYTES = 12 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
ALLERGENS = ['우유', '땅콩', '밀', '대두', '달걀', '새우', '오징어', '게', '조개류', '쇠고기', '돼지고기', '닭고기', '메밀', '고등어', '복숭아', '토마토', '호두', '잣']

