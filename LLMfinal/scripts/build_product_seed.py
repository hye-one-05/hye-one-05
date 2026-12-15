"""Build six reviewed development products from separate manufacturer HTML.

Run only after reviewing each panel below; no evaluation annotations are read.
"""
from pathlib import Path
import hashlib,html,json,re,sys
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.product_db import Product

definitions=[
 ('S001','23',0,'orion-kkobuk-corn-80g-kr','꼬북칩 콘스프맛','꼬북칩','콘스프맛','80g',['꼬북칩콘스프맛'],['밀','우유','대두','쇠고기']),
 ('S001','23',1,'orion-kkobuk-churros-80g-kr','꼬북칩 초코츄러스맛','꼬북칩','초코츄러스맛','80g',['꼬북칩초코츄러스맛'],['밀','우유','대두','쇠고기']),
 ('S002','21',0,'orion-squid-peanut-98g-kr','오징어땅콩','오징어땅콩',None,'98g',['오징어땅콩'],['밀','땅콩','오징어','새우','게','조개류']),
 ('S003','18',0,'orion-chicken-sweet-65g-kr','치킨팝 닭강정맛','치킨팝','닭강정맛','65g',['치킨팝닭강정맛'],['밀','대두','토마토','쇠고기','닭고기','새우']),
 ('S003','18',1,'orion-chicken-cheese-65g-kr','치즈뿌린 치킨팝','치킨팝','치즈뿌린','65g',['치즈뿌린치킨팝'],['밀','우유','대두','쇠고기','닭고기']),
 ('S004','131',0,'orion-nurungji-75g-kr','뉴룽지','뉴룽지',None,'75g',['뉴룽지'],['쇠고기']),
]

def main():
    rows=[]
    for source_id,goods,index,pid,name,family,variant,quantity,aliases,allergens in definitions:
        path=ROOT/'data/raw/catalog_sources'/f'{source_id}.html';raw=path.read_bytes();text=raw.decode('utf-8')
        blocks=re.split(r'<div class="inConts goods-view"[^>]*>',text)[1:];block=blocks[index]
        summary=block.split('<div class="prd-detail">')[0]
        pairs=dict((html.unescape(re.sub('<[^>]+>','',a)).strip(),html.unescape(re.sub('<[^>]+>','',b)).strip()) for a,b in re.findall(r'<dt>(.*?)</dt>\s*<dd>(.*?)</dd>',summary,re.S))
        assert pairs['중량']==quantity
        quote=pairs['알러지 성분'];assert all(a in quote for a in allergens)
        # Page JS switches .goods-view by data-index; don't use the shared front thumbnail as a SKU anchor.
        if variant:
            tabs=re.findall(r'<li[^>]+data-index="(\d+)"[^>]*>(.*?)</li>',block,re.S)
            label=next(html.unescape(re.sub('<[^>]+>','',label)).strip() for key,label in tabs if int(key)==index)
            assert variant in label
        row={'id':pid,'name':name,'family':family,'aliases':aliases,'brand':'오리온','brand_aliases':['오리온','ORION'],
             'variant':variant,'quantity':quantity,'country':'KR','barcodes':[],
             'declarations':[{'allergen':a,'kind':'CONTAINS','quote':quote} for a in allergens],
             'ingredients':None,'precaution_text':None,'sugar':None,
             'source':{'kind':'manufacturer','name':'오리온 공식 상품정보','url':f'https://www.orionworld.com/goods/view/27?category=0102&goodsno={goods}',
                       'retrieved_at':datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),'sha256':hashlib.sha256(raw).hexdigest(),
                       'locator':f'.goods-view[{index}] .summary; data-index={index}; allergen heading and quantity only'},
             'reviewed':True,'review_note':'도우미가 새 제조사 HTML의 제품 패널·맛 탭 순서·중량·양성 알레르기 목록을 대조함. 독립 사람 검수 아님. 원재료/혼입/당류/바코드는 미확인. 공용 전면 썸네일은 제품별 식별 근거로 등록하지 않음.'}
        rows.append(Product.model_validate(row).model_dump(mode='json'))
    out=ROOT/'data/products/catalog.json';out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'products':len(rows),'source':'four separately fetched manufacturer HTML pages, development families only','evaluation_annotations_read':False},ensure_ascii=False))

if __name__=='__main__':main()
