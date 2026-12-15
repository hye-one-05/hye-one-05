"""Frozen development/extra-source/stress checks; real local OCR, AI forbidden."""
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
import hashlib,io,json,sys,time,urllib.request,urllib.parse
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from PIL import Image,ImageEnhance,ImageDraw,ImageFont
from eyes.product_db import load_products
from eyes.shopping import analyze
from eyes.personalization import Profile
from eyes.imaging import prepare_image
from eyes.ocr import read_image

EXTRA=['덴마크 버터우유','덴마크 딸기딸기 우유','You us 망고우유','You us 코코넛우유']
CODE=['src/eyes/front_fields.py','src/eyes/front_lookup.py','src/eyes/front_latin.py','src/eyes/ocr.py','src/eyes/shopping.py']
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,data):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

def main():
    folder=ROOT/'experiments/front_auto_v2';private=ROOT/'.local/front_auto_v2';private.mkdir(parents=True,exist_ok=True)
    sources=json.loads((ROOT/'data/products/haccp_source_records.json').read_text(encoding='utf-8'));products=load_products()
    snapshots={name:digest(ROOT/name) for name in CODE};save(folder/'algorithm_snapshot.json',{'created_at':datetime.now(timezone.utc).isoformat(),'source_hashes':snapshots,'extra_names_selected_before_ocr':EXTRA,'scope':'same-source extra photographs, no independent physical-camera benchmark'})
    baseline=json.loads((folder/'baseline_probe.json').read_text(encoding='utf-8'));cases=[{'split':'development','name':c['expected_name'],'path':c['image_path'],'expected_id':c['expected_product_id'],'must_abstain':False} for c in baseline['cases']]
    requests=0
    for name in EXTRA:
        p=next(p for p in products if p.name==name);path=private/(p.id+'.jpg')
        if not path.exists():
            url=sources[p.source.sha256]['record']['imgurl1'];parts=urllib.parse.urlparse(url)
            if parts.hostname not in {'www.haccp.or.kr','haccp.or.kr'}:raise ValueError('Unexpected public image host')
            requests+=1
            with urllib.request.urlopen(urllib.parse.urlunparse(parts._replace(scheme='https')),timeout=20) as response:
                if urllib.parse.urlparse(response.geturl()).hostname not in {'www.haccp.or.kr','haccp.or.kr'}:raise ValueError('Unexpected image redirect')
                data=response.read(2_000_001)
            if len(data)>2_000_000:raise ValueError('Public image too large')
            with Image.open(io.BytesIO(data)) as image:image.verify()
            path.write_bytes(data)
        cases.append({'split':'extra_source','name':name,'path':path.relative_to(ROOT).as_posix(),'expected_id':p.id,'must_abstain':False})
    target=next(c for c in cases if c['name']=='덴마크 드링킹 요구르트 복숭아')
    original=Image.open(ROOT/target['path']).convert('RGB')
    for label,image in [('rotation_5deg',original.rotate(5,resample=Image.Resampling.BICUBIC,fillcolor='white')),('brightness_085',ImageEnhance.Brightness(original).enhance(.85)),('jpeg_65',original)]:
        path=private/(label+'.jpg');image.save(path,quality=65 if label=='jpeg_65' else 90)
        cases.append({'split':'synthetic_positive','name':label,'path':path.relative_to(ROOT).as_posix(),'expected_id':target['expected_id'],'must_abstain':False})
    normalized,meta=prepare_image((ROOT/target['path']).read_bytes());base=Image.open(io.BytesIO(normalized)).convert('RGB');lines=read_image(normalized)['lines']
    quantity=next(x for x in lines if '310' in x['text']);xs=[p[0] for p in quantity['polygon']];ys=[p[1] for p in quantity['polygon']]
    # Remove the entire bottom quantity line. A brand/flavour match alone cannot
    # silently borrow a missing quantity from the DB.
    masked=base.copy();ImageDraw.Draw(masked).rectangle((min(xs)-4,min(ys)-4,max(xs)+4,max(ys)+4),fill='white')
    path=private/'quantity_hidden.png';masked.save(path);cases.append({'split':'synthetic_negative','name':'quantity_hidden','path':path.relative_to(ROOT).as_posix(),'expected_id':None,'must_abstain':True})
    altered=base.copy();draw=ImageDraw.Draw(altered);draw.rectangle((min(xs)-4,min(ys)-4,max(xs)+4,max(ys)+4),fill='white')
    draw.text((min(xs),min(ys)-2),'200mL',font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',13),fill='black')
    path=private/'quantity_changed_200ml.png';altered.save(path);cases.append({'split':'synthetic_negative','name':'quantity_changed_200ml','path':path.relative_to(ROOT).as_posix(),'expected_id':None,'must_abstain':True})
    dataset=[{**c,'image_sha256':digest(ROOT/c['path'])} for c in cases];save(folder/'dataset.json',dataset)
    results=[]
    for case in dataset:
        start=time.perf_counter()
        try:
            with patch('eyes.pipeline.extract_image',side_effect=AssertionError('AI forbidden in local evaluation')):
                result,facts=analyze((ROOT/case['path']).read_bytes(),Profile(allergens=['우유','땅콩']))
            record=facts[0].get('catalog_record');matched=record['id'] if record else None
            row={**case,'matched_id':matched,'method':result.get('catalog_lookup',{}).get('method'),'candidate_ids':[c['id'] for c in result.get('front_candidates',[])],
                'correct_auto':bool(matched and matched==case['expected_id'] and not case['must_abstain']),
                'wrong_auto':bool(matched and (matched!=case['expected_id'] or case['must_abstain'])),
                'seconds':round(time.perf_counter()-start,3),'ocr':facts[0]['ocr']}
        except AssertionError:
            row={**case,'matched_id':None,'correct_auto':False,'wrong_auto':False,'label_fallback_blocked':True,'seconds':round(time.perf_counter()-start,3)}
        results.append(row);save(folder/'evaluation.json',{'created_at':datetime.now(timezone.utc).isoformat(),'source_hashes':snapshots,'image_requests_this_run':requests,'new_gemini_calls':0,'cases':results,'scope':'development8 + untuned extra source4 + synthetic variants5; source metadata expectations, not human-verified physical recognition'})
        print(json.dumps({k:v for k,v in row.items() if k not in ['ocr','path','image_sha256']},ensure_ascii=False),flush=True)
    assert snapshots=={name:digest(ROOT/name) for name in CODE},'Algorithm changed during evaluation'
    assert not any(row['wrong_auto'] for row in results),'Wrong automatic identity detected'
    summary={split:{'count':len([r for r in results if r['split']==split]),'correct_auto':sum(r['correct_auto'] for r in results if r['split']==split),'wrong_auto':sum(r['wrong_auto'] for r in results if r['split']==split),'expected_candidate_or_auto':sum(r['correct_auto'] or r['expected_id'] in r.get('candidate_ids',[]) for r in results if r['split']==split)} for split in sorted({r['split'] for r in results})}
    save(folder/'summary.json',{'before_development_auto':0,'after':summary,'new_gemini_calls':0,'extra_image_requests':requests,'source_hashes':snapshots,'scope':'source-paired development/extra images and synthetic stress only; not independent human or physical-camera validation'})
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':main()
