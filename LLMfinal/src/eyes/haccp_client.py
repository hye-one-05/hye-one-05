"""Bounded HTTPS reads from the official endpoint; never log a keyed URL."""
import json,urllib.request,urllib.parse,urllib.error
from .credentials import load_haccp_api_key,CredentialError

ENDPOINT='https://apis.data.go.kr/B553748/CertImgListServiceV3/getCertImgListServiceV3'


class HaccpError(RuntimeError):pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise HaccpError('HACCP 조회 주소 변경을 확인해야 합니다. 인증키를 다른 주소로 전달하지 않았습니다.')


def fetch_products(query,rows=5):
    if not query.strip() or len(query)>80 or not 1<=rows<=20:raise ValueError('제품명 1~80자, 최대 20개로 조회해 주세요.')
    return fetch_catalog_page(product_name=query.strip(),rows=rows)


def fetch_catalog_page(*,product_name=None,product_kind=None,page=1,rows=100):
    """Page public metadata only. Callers must bound total pages and retain provenance."""
    if not 1<=rows<=100 or not 1<=page<=1000:raise ValueError('한 번에 100개 이하, 올바른 페이지 번호가 필요합니다.')
    if any(value is not None and (not value.strip() or len(value)>80) for value in [product_name,product_kind]):raise ValueError('조회 조건은 1~80자로 입력해 주세요.')
    key=load_haccp_api_key()
    params={'ServiceKey':key,'returnType':'json','pageNo':str(page),'numOfRows':str(rows)}
    if product_name:params['prdlstNm']=product_name.strip()
    if product_kind:params['prdkind']=product_kind.strip()
    request=urllib.request.Request(ENDPOINT+'?'+urllib.parse.urlencode(params),headers={'User-Agent':'EYES-local-coursework/0.1','Accept':'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request,timeout=20) as response:raw=response.read(4_000_001)
    except urllib.error.HTTPError as error:raise HaccpError(f'HACCP HTTP {error.code}: 활용 승인·인증키 반영·서버 상태를 확인해 주세요.') from None
    except (OSError,urllib.error.URLError):raise HaccpError('HACCP 서버에 연결하지 못했습니다. 잠시 후 다시 확인해 주세요.') from None
    if len(raw)>4_000_000:raise HaccpError('HACCP 응답이 큽니다. 조회 개수를 줄여 주세요.')
    text=raw.decode('utf-8-sig',errors='replace').replace(key,'[redacted]')
    try:return json.loads(text)
    except ValueError:raise HaccpError('HACCP가 JSON 대신 오류 또는 다른 형식으로 응답했습니다. 활용 승인과 인증키 반영 상태를 확인해 주세요.') from None
