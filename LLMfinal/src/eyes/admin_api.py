"""Authenticated local administration; food evidence is never edited in place."""
from fastapi import APIRouter,Request,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from . import accounts,product_db,admin_store

router=APIRouter(prefix='/api/admin')


def require_admin(request):
    session=accounts.get_session(request.cookies.get(accounts.COOKIE_NAME))
    if not session:raise HTTPException(401,'관리자 계정으로 로그인해 주세요.')
    if session['user'].get('role')!='admin':raise HTTPException(403,'관리자 권한이 필요한 화면입니다.')
    return session['user']


@router.get('/overview')
def overview(request:Request):
    require_admin(request)
    controls=admin_store.product_controls();products=product_db.load_products(include_disabled=True)
    with accounts.database() as db:
        members=db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        disabled=db.execute('SELECT COUNT(*) FROM account_controls WHERE disabled=1').fetchone()[0]
    return {'products':len(products),'active_products':sum(not controls.get(p.id,{}).get('disabled') for p in products),'members':members,'disabled_members':disabled,'analysis_totals':admin_store.totals(),'analytics_scope':'사진·프로필·상품명·요청자 식별자 없이 건수와 처리시간만 집계합니다.'}


@router.get('/products')
def products(request:Request,q:str='',page:int=1):
    require_admin(request);q=q.strip().casefold()[:80];page=max(1,page)
    controls=admin_store.product_controls()
    rows=[p for p in product_db.load_products(include_disabled=True) if q in (p.name+' '+(p.manufacturer or p.brand)).casefold()]
    return {'total':len(rows),'page':page,'page_size':4,'items':[{**p.model_dump(mode='json'),'disabled':bool(controls.get(p.id,{}).get('disabled')),'admin_note':controls.get(p.id,{}).get('note','')} for p in rows[(page-1)*4:page*4]]}


class ProductControl(BaseModel):
    model_config=ConfigDict(extra='forbid')
    disabled:bool
    note:str=Field(default='',max_length=500)


@router.put('/products/{product_id}')
def product_state(product_id:str,payload:ProductControl,request:Request):
    require_admin(request)
    if not any(p.id==product_id for p in product_db.load_products(include_disabled=True)):raise HTTPException(404,'상품을 찾지 못했습니다.')
    admin_store.set_product(product_id,payload.disabled,payload.note)
    return {'saved':True,'disabled':payload.disabled}


@router.get('/members')
def members(request:Request,q:str='',page:int=1):
    require_admin(request);q=q.strip().casefold()[:80];page=max(1,page)
    with accounts.database() as db:
        rows=[dict(x) for x in db.execute("SELECT u.id,u.username,u.display_name,u.created,COALESCE(c.role,'user') AS role,COALESCE(c.disabled,0) AS disabled FROM users u LEFT JOIN account_controls c ON c.user_id=u.id ORDER BY u.created DESC")]
    rows=[x for x in rows if q in (x['username']+' '+x['display_name']).casefold()]
    return {'total':len(rows),'page':page,'page_size':4,'items':rows[(page-1)*4:page*4]}


class MemberControl(BaseModel):
    model_config=ConfigDict(extra='forbid')
    disabled:bool


@router.put('/members/{user_id}')
def member_state(user_id:str,payload:MemberControl,request:Request):
    actor=require_admin(request)
    if user_id==actor['id']:raise HTTPException(409,'현재 사용 중인 관리자 계정은 이 화면에서 정지할 수 없습니다.')
    with accounts.database() as db:
        if not db.execute('SELECT id FROM users WHERE id=?',(user_id,)).fetchone():raise HTTPException(404,'회원을 찾지 못했습니다.')
        row=db.execute('SELECT role FROM account_controls WHERE user_id=?',(user_id,)).fetchone()
        role=row['role'] if row else 'user'
        if payload.disabled and role=='admin':
            count=db.execute("SELECT COUNT(*) FROM account_controls WHERE role='admin' AND disabled=0").fetchone()[0]
            if count<=1:raise HTTPException(409,'마지막 활성 관리자는 정지할 수 없습니다.')
        db.execute('INSERT OR REPLACE INTO account_controls VALUES (?,?,?)',(user_id,role,int(payload.disabled)))
        if payload.disabled:db.execute('DELETE FROM auth_sessions WHERE user_id=?',(user_id,))
    return {'saved':True,'disabled':payload.disabled}
