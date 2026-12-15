"""Offline HACCP response staging. No network call or automatic fact approval."""
import hashlib,json,re
from datetime import datetime,timezone
from .product_db import valid_gtin

PORTAL='https://www.data.go.kr/data/15033307/openapi.do'


def stage_response(payload):
    if not isinstance(payload,dict):raise ValueError('HACCP 응답 JSON 객체가 필요합니다.')
    response=payload.get('response',payload)
    if not isinstance(response,dict):raise ValueError('HACCP 응답 본문을 확인해 주세요.')
    header=response.get('header',{})
    code=str(header.get('resultCode','00'))
    if code not in {'00','0','INFO-000','OK'}:raise ValueError('HACCP 응답이 성공 상태가 아닙니다. 인증·승인·조회 한도를 확인해 주세요.')
    body=response.get('body')
    if not isinstance(body,dict):raise ValueError('HACCP 제품 응답 body가 없습니다. 오류 응답인지 확인해 주세요.')
    items=body.get('items',body.get('item',[]))
    if isinstance(items,dict):items=items.get('item',[])
    if isinstance(items,dict):items=[items]
    if items is None:items=[]
    if not isinstance(items,list) or len(items)>100:raise ValueError('한 번에 100개 이하의 제품 응답을 넣어 주세요.')
    staged=[];now=datetime.now(timezone.utc).isoformat()
    for entry in items:
        if not isinstance(entry,dict):raise ValueError('제품 응답 형식을 확인해 주세요.')
        row=entry.get('item',entry)
        if not isinstance(row,dict):raise ValueError('제품 응답 형식을 확인해 주세요.')
        text=lambda key:str(row.get(key) or '').strip() or None
        name=text('prdlstNm');report=text('prdlstReportNo')
        if not name or not report:raise ValueError('제품명과 품목보고번호가 필요합니다.')
        barcode_text=text('barcode') or ''
        compact=re.sub(r'\s','',barcode_text)
        candidates=[compact] if valid_gtin(compact) else re.findall(r'(?<!\d)[0-9]{8,14}(?!\d)',barcode_text)
        barcodes=sorted({x for x in candidates if valid_gtin(x)})
        staged.append({'source_kind':'haccp','source_url':PORTAL,'retrieved_at':now,
            'raw_record_sha256':hashlib.sha256(json.dumps(row,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
            'report_number':report,'name':name,'manufacturer':text('manufacture'),'seller':text('seller'),'food_type':text('prdkind'),'product_group':text('productGb'),
            'quantity':text('capacity'),'barcodes':barcodes,'ingredients_text':text('rawmtrl'),
            'allergy_text':text('allergy'),'nutrition_text':text('nutrient'),
            'front_image_url':text('imgurl1'),'label_image_url':text('imgurl2'),
            'reviewed':False,'activation':'staging_only','missing_fields':[key for key in ['rawmtrl','allergy','barcode','capacity','imgurl1'] if not text(key)]})
    return staged
