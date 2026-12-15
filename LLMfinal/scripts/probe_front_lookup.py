"""Small public front-image probe, real CPU OCR, no AI calls. Images stay private."""
from pathlib import Path
import io,json,sys,urllib.request,urllib.parse
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from PIL import Image
from eyes.product_db import load_products
from eyes.shopping import analyze
from eyes.personalization import Profile

NAMES=['꼬북칩 콘스프맛','꼬북칩 스윗시나몬맛','포카칩오리지널','포카칩어니언맛','덴마크 드링킹 요구르트 복숭아','달콤한베지밀비검은콩두유','서울우유 딸기','바나나라떼']

def main():
    folder=ROOT/'.local/front_lookup';folder.mkdir(parents=True,exist_ok=True)
    output=ROOT/'experiments/front_lookup';output.mkdir(parents=True,exist_ok=True)
    sources=json.loads((ROOT/'data/products/haccp_source_records.json').read_text(encoding='utf-8'));checks=[];requests=0
    for name in NAMES:
        product=next((p for p in load_products() if p.name==name and p.source.kind=='haccp'),None)
        if not product:continue
        path=folder/(product.id+'.jpg')
        try:
            if not path.exists():
                raw=sources[product.source.sha256]['record'];url=raw.get('imgurl1','')
                parsed=urllib.parse.urlparse(url)
                if parsed.hostname not in {'www.haccp.or.kr','haccp.or.kr'}:raise ValueError('image host not approved')
                url=urllib.parse.urlunparse(parsed._replace(scheme='https'));requests+=1
                with urllib.request.urlopen(url,timeout=15) as response:
                    if urllib.parse.urlparse(response.geturl()).hostname not in {'www.haccp.or.kr','haccp.or.kr'}:raise ValueError('image redirect not approved')
                    data=response.read(2_000_001)
                if len(data)>2_000_000:raise ValueError('image size limit')
                with Image.open(io.BytesIO(data)) as image:image.verify()
                path.write_bytes(data)
            with patch('eyes.pipeline.extract_image',side_effect=AssertionError('AI disabled for front probe')):
                result,facts=analyze(path.read_bytes(),Profile(allergens=['우유','땅콩']))
            p=facts[0].get('catalog_record');checks.append({'expected_product_id':product.id,'expected_name':name,'source_sha256':product.source.sha256,'image_path':path.relative_to(ROOT).as_posix(),'status':result['catalog_lookup']['status'],'matched_id':p['id'] if p else None,'method':result['catalog_lookup'].get('method'),'candidate_ids':[c['id'] for c in result.get('front_candidates',[])],'ocr':[{'text':x['text'],'confidence':x['confidence']} for x in facts[0]['ocr']['lines']],'correct_auto_match':p is not None and p['id']==product.id})
            print(json.dumps({k:v for k,v in checks[-1].items() if k not in ['ocr','image_path','source_sha256']},ensure_ascii=False),flush=True)
        except (OSError,ValueError,AssertionError) as error:
            checks.append({'expected_product_id':product.id,'expected_name':name,'error':type(error).__name__,'auto_match':False});print(json.dumps(checks[-1],ensure_ascii=False),flush=True)
        finally:(output/'public_front_probe.json').write_text(json.dumps({'scope':'public HACCP front images used for development; source-paired expectations, not independently human-verified camera accuracy benchmark','requests_this_run':requests,'new_gemini_calls':0,'images_kept_private':True,
            'automatic_correct':sum(bool(c.get('correct_auto_match')) for c in checks),
            'expected_in_candidates':sum(c['expected_product_id'] in c.get('candidate_ids',[]) for c in checks),'cases':checks},ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
