"""Materialize the visually inspected manufacturer label test inputs.

References are assistant transcriptions, NOT independent human gold. Manufacturer
originals stay local. No fabricated text or reconstruction is used in image inputs.
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib
import json
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
SPECS={
 'L001':('L001_6a2931d4d689.webp',None,'단백질바',{'우유':'CONTAINS','땅콩':'CONTAINS','밀':'MAY_CONTAIN'},10,50,'g','1봉지(50g)당','full_label_detail'),
 'L002':('L002_8d2f88454f1d.jpg',None,'단백질바 저당',{'우유':'CONTAINS','땅콩':'CONTAINS','밀':'MAY_CONTAIN'},2.4,50,'g','1개(50g)당','full_package_design'),
 'L003':('L003_adf471ea52cf.jpg',None,'닥터유 프로 단백질 드링크 초코',{'우유':'CONTAINS','땅콩':'MAY_CONTAIN','밀':'MAY_CONTAIN'},1,250,'ml','총내용량 250ml당','full_package_design'),
 'L004':('L004_e4fa7b9dca88.png',None,'에너지바 저당',{'우유':'UNKNOWN','땅콩':'UNKNOWN','밀':'UNKNOWN'},2.4,50,'g','1개(50g)당','nutrition_and_marketing_front_only'),
 'L005':('L005_247d3b954784.webp',(0,2400,3200,4918),'단백질칩 칠리살사맛',{'우유':'MAY_CONTAIN','땅콩':'MAY_CONTAIN','밀':'CONTAINS'},6,60,'g','총내용량 60g당','full_label_detail_crop'),
 'L006':('L006_4f42a41965fd.webp',(0,6000,1000,8000),'단백질파우더 마케팅 일부',{'우유':'UNKNOWN','땅콩':'UNKNOWN','밀':'UNKNOWN'},None,None,None,None,'marketing_claim_only_control'),
 'L007':('L007_ec0312cafd1b.jpg',None,'오!그래놀라 저당 카카오',{'우유':'CONTAINS','땅콩':'CONTAINS','밀':'CONTAINS'},4.9,100,'g','100g당','full_package_design'),
}


def main():
    probes=json.loads((ROOT/'data/manifests/label_source_probe.json').read_text(encoding='utf-8'))
    assert len(probes)==7
    entries=[]
    for probe in probes:
        filename,box,name,allergens,sugar,amount,unit,basis,scope=SPECS[probe['id']]
        source=next(a for a in probe['assets'] if Path(a['path']).name==filename)
        parent=ROOT/source['path'];image_path=parent
        if box:
            image_path=parent.with_name(probe['id']+'_selected.png')
            with Image.open(parent) as image:image.crop(box).save(image_path)
        with Image.open(image_path) as image:size=list(image.size)
        entries.append({'id':probe['id'],'name':name,'manufacturer':'오리온','family':probe['family'],'split':probe['split'],
            'source_type':'official_manufacturer_label_detail_image' if scope!='marketing_claim_only_control' else 'official_marketing_detail_image',
            'source_url':probe['source_url'],'asset_source_url':source['source_url'],
            'image_path':image_path.relative_to(ROOT).as_posix(),'partial_image_path':image_path.relative_to(ROOT).as_posix(),'default_view':'full',
            'retrieved_at':probe['retrieved_at'],'input_scope':scope,'image_metadata':{'pixels':size,'sha256':hashlib.sha256(image_path.read_bytes()).hexdigest()},
            'derivation':{'parent_path':source['path'],'parent_sha256':source['sha256'],'crop_box_xyxy':box,'method':'unmodified original' if not box else 'lossless crop; no added text'},
            'visible_reference':{'profile_allergens':allergens,'sugar':{'value_g':sugar,'basis_amount':amount,'basis_unit':unit,'basis_text':basis},
                                 'full_label_coverage_certified':False},
            'review_status':'assistant_visual_transcription','user_review_status':'pending','human_gold':False,
            'source_note':('원재료·함유/혼입 표시가 보이지 않는 앞면이다. 견과류 그림/마케팅 비율로 알레르기 선언을 만들지 않는다. 판매단위와 그림의 포장 개수는 다를 수 있다.' if probe['id']=='L004' else
                           '영양표가 아닌 마케팅의 당 1g 문구다. 당류 항목·영양표로 자동 승격하지 않는 제한 입력 대조군이다.' if probe['id']=='L006' else
                           '제조사가 공개한 표시사항 이미지/포장 도안이며 실제 카메라 촬영 사진이 아니다.'),
            'copyright':probe['copyright']})
    target=ROOT/'data/manifests/label_catalog.json';target.write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'entries':len(entries),'development':sum(x['split']=='development' for x in entries),'evaluation':sum(x['split']=='evaluation' for x in entries),'human_gold':False},ensure_ascii=False))


if __name__=='__main__':main()
