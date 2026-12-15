"""Record the assistant's direct visual inspection, never a human review."""
import hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes import verification

# Transcribed after opening every original image in this development thread.
# UNKNOWN means not established by the visible panel, never physical absence.
CHECKED={
 'S001':{'name':'꼬북칩','quantity':'80g','allergens':{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'CONTAINS'},
   'evidence':['알러지 성분','밀, 우유, 대두, 쇠고기'],
   'notes':['두 맛의 포장 그림과 하나의 공통 알러지 성분 항목이 보임. 그림의 맛 이름에서 성분을 추가 추정하지 않음.']},
 'S002':{'name':'오징어땅콩','quantity':'98g','allergens':{'우유':'UNKNOWN','땅콩':'CONTAINS','밀':'CONTAINS'},
   'evidence':['알러지 성분','밀,땅콩,오징어,새우,게,조개류(굴)','함유']},
 'S003':{'name':'치킨팝','quantity':'65g','allergens':{'우유':'UNKNOWN','땅콩':'UNKNOWN','밀':'CONTAINS'},
   'evidence':['알러지 성분','밀,대두,토마토,쇠고기,닭고기,새우','함유'],
   'notes':['치즈 맛 포장 그림만으로 우유를 확인하지 않음. 사진에 제시된 표시 항목만 검수함.']},
 'S004':{'name':'뉴룽지','quantity':'75g','allergens':{'우유':'UNKNOWN','땅콩':'UNKNOWN','밀':'UNKNOWN'},
   'evidence':['알러지 성분','쇠고기'],
   'notes':['세 대상 성분의 물리적 부재를 뜻하지 않음. 전체 포장 원재료/혼입 표시를 확인한 자료가 아님.']},
 'S005':{'name':'포카칩','quantity':'66g','allergens':{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'UNSCORABLE'},
   'evidence':['오리지널 : 우유, 대두, 쇠고기 함유','어니언 : 밀, 우유, 대두 함유'],
   'notes':['우유는 두 맛에 모두 명시됨. 밀은 맛별 표기가 달라 현재 한 상품의 판정을 정할 수 없어 채점 제외. 실제 미함유 판정이 아님.']},
 'S006':{'name':'썬','quantity':'80g','allergens':{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'CONTAINS'},
   'evidence':['알러지 성분','밀,달걀,우유,대두,쇠고기,닭고기','함유']},
 'S007':{'name':'스윙칩','quantity':'60g','allergens':{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'CONTAINS'},
   'evidence':['알러지 성분','밀,우유,대두,토마토,쇠고기 함유']},
 'S008':{'name':'오!감자','quantity':'50g','allergens':{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'CONTAINS'},
   'evidence':['알러지 성분','밀,우유,대두,돼지고기,쇠고기,','오징어,새우 함유']},
 'L002':{'name':'단백질바 저당','quantity':'총600g (50g × 12개)','allergens':{'우유':'CONTAINS','땅콩':'CONTAINS','밀':'MAY_CONTAIN'},
   'evidence':['우유, 대두, 땅콩 함유','밀, 달걀, 호두, 복숭아, 토마토, 돼지고기, 쇠고기, 닭고기, 오징어, 새우, 게, 조개류(굴, 홍합 포함) 혼입가능'],
   'sugar':{'value_g':2.4,'basis_amount':50,'basis_unit':'g','basis_text':'1개(50g)당'},
   'sugar_evidence':['총 내용량 600 g(50 g × 12개)','1개(50 g)당 248 kcal','당류 2.4 g 2 %'],
   'notes':['당류 기준은 총600g이 아닌1개50g. 원재료 설명과 별도로 함유/혼입 문구를 구분함.']},
 'L003':{'name':'닥터유 프로 단백질 드링크 초코','quantity':'250mL','allergens':{'우유':'CONTAINS','땅콩':'MAY_CONTAIN','밀':'MAY_CONTAIN'},
   'evidence':['우유, 대두 함유','밀, 달걀, 땅콩, 호두, 잣, 복숭아, 토마토, 메밀, 돼지고기, 쇠고기, 닭고기, 오징어, 새우, 게, 고등어, 아황산류, 조개류 혼입가능'],
   'sugar':{'value_g':1,'basis_amount':250,'basis_unit':'ml','basis_text':'총내용량250mL당'},
   'sugar_evidence':['총 내용량 250 mL','총 내용량당','당류 1 g 1 %'],
   'zoom_regions':[{'box':[705,595,910,780],'scale':4,'purpose':'함유 및 혼입 문구'},
                   {'box':[15,392,215,666],'scale':3,'purpose':'총내용량·당류·기준량'}],
   'notes':['원본 픽셀의 확대 뷰에서 밀·땅콩·혼입가능 문맥을 직접 읽음. 당류1g과 일일기준치1%를 구분함.']}
}

def main():
    target=ROOT/'data/annotations/assistant_visual_service_review_v1.json'
    if target.exists():raise FileExistsError('이미 고정된 AI 검수를 덮어쓰지 않습니다.')
    rows=[]
    for sample in verification.protocol()['samples']:
        data=CHECKED[sample['id']];image=verification.image_path(sample['id'])
        rows.append({'id':sample['id'],'image_path':sample['image_path'],'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
            'source_url':sample['source_url'],'product_name':data['name'],'net_quantity':data['quantity'],
            'allergens':data['allergens'],'allergen_scoreable':{a:s!='UNSCORABLE' for a,s in data['allergens'].items()},
            'allergen_evidence':data['evidence'],
            'sugar':data.get('sugar',{'value_g':None,'basis_amount':None,'basis_unit':None,'basis_text':None}),
            'sugar_scoreable':True,'sugar_evidence':data.get('sugar_evidence',[]),
            'notes':data.get('notes',[])+([] if 'sugar' in data else ['이 사진에 당류 수치·기준량 표시가 보이지 않음. 0g으로 처리하지 않음.']),
            'zoom_regions':data.get('zoom_regions',[]),'reviewed_by':'assistant_visual_inspection'})
    value={'version':'assistant_visual_service_review_v1','at':datetime.now(timezone.utc).isoformat(),
        'reviewer_type':'AI_assistant','reviewer_also_developer':True,'prior_reference_seen':True,'prior_comparison_outputs_seen':True,
        'human_reviewed':False,'independent_human_gold':False,'scope':'known public images; direct assistant visual rereview including original-pixel crops; not human, blind, physical-package or medical-safety validation',
        'new_gemini_calls':0,'rows':rows}
    target.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'ai_reviewed_products':len(rows),'human_reviews_created':0,'excluded_allergen_items':sum(not s for r in rows for s in r['allergen_scoreable'].values())}))

if __name__=='__main__':main()
