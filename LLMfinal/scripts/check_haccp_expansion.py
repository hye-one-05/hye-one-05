"""Offline metadata integrity + mocked OCR routing; no camera accuracy claim."""
from pathlib import Path
import hashlib,io,json,sys,time,urllib.request
from datetime import datetime,timezone
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
sys.path.insert(0,str(ROOT))
from PIL import Image
from fastapi.testclient import TestClient
from eyes import product_db as db
from eyes.personalization import Profile
from eyes.config import ALLERGENS
from app import app

def observation(text,codes):return {'text':text,'normalized':db.normalized(text),'barcodes':codes,'quantities':db.quantities(text)}

def main():
    start=time.perf_counter();products=db.load_products();haccp=[p for p in products if p.source.kind=='haccp']
    sources=json.loads((ROOT/'data/products/haccp_source_records.json').read_text(encoding='utf-8'))
    audit=json.loads((ROOT/'experiments/haccp_expansion/audit.json').read_text(encoding='utf-8'))
    conflicting=set(audit['conflicting_barcodes']);all_codes=[];checks=[];cases=[]
    for p in haccp:
        raw=sources[p.source.sha256]['record'];digest=hashlib.sha256(json.dumps(raw,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        assert digest==p.source.sha256 and raw['rawmtrl'].strip()==p.ingredients
        assert p.require_label_verification and not(set(p.barcodes)&conflicting)
        for code in p.barcodes:
            for text in ['',p.name+' '+p.quantity]:
                match=db.lookup(observation(text,[code]),products)
                assert match['status']=='matched' and match['product']['id']==p.id,(p.name,text,match['status'])
            all_codes.append(code)
        actual={}
        for subset in [ALLERGENS[:9],ALLERGENS[9:]]:
            result=db.describe_catalog(p.model_dump(mode='json'),Profile(allergens=subset))
            actual.update({r['allergen']:r['decision'] for r in result['allergen_results']})
            assert result['needs_additional_image'] and result['sugar'] is None
        declared={d.allergen:d.kind for d in p.declarations}
        assert actual=={a:declared.get(a,'UNKNOWN') for a in ALLERGENS},p.name
        if p.match_policy=='barcode_only':assert db.lookup(observation(p.name+' '+p.brand+' '+p.quantity,[]),products).get('product',{} )!=p.model_dump(mode='json')
    assert len(all_codes)==len(set(all_codes));checks.extend(['all activated HACCP original row hashes and ingredients match','all HACCP barcode and barcode+name+quantity lookup identities match','no active conflicting or duplicate barcode','all 18 profile allergen decisions match positive declarations or UNKNOWN','all HACCP records request current label; sugar remains unknown'])
    image=io.BytesIO();Image.new('RGB',(220,160),'blue').save(image,'PNG')
    client=TestClient(app)
    for name in ['포카칩오리지널','덴마크 드링킹 요구르트 복숭아']:
        p=next(p for p in haccp if p.name==name)
        ocr={'lines':[{'text':p.barcodes[0],'confidence':.99,'id':'L1','polygon':[[0,0],[200,0],[200,30],[0,30]]}],'engine':'mock-for-routing','cache_hit':True}
        with patch('eyes.shopping.read_image',return_value=ocr),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.pipeline.extract_image',side_effect=AssertionError('Unexpected AI call')):
            response=client.post('/api/analyze',data={'profile':json.dumps({'allergens':['우유','대두','복숭아']},ensure_ascii=False)},files={'image':('routing.png',image.getvalue(),'image/png')})
        assert response.status_code==200,response.text
        data=response.json();assert data['source_mode']=='catalog' and data['needs_additional_image'];assert all(e['status']=='CATALOG_SUPPORTED' for e in data['evidence'])
        cases.append({'name':p.name,'barcode':p.barcodes[0],'source_mode':data['source_mode'],'allergen_results':data['allergen_results'],'speech':data['speech'],'scope':'real public row + mocked barcode OCR, not physical recognition'})
    checks.append('two real HACCP rows through API with mocked OCR and AI forbidden')
    with urllib.request.urlopen('http://127.0.0.1:8765/api/health',timeout=10) as response:health=json.load(response)
    with urllib.request.urlopen('http://127.0.0.1:8765/api/products',timeout=10) as response:public=json.load(response)
    assert health['catalog_products']==len(products)==len(public)
    assert sum(x['review_method']=='automated_public_record' for x in public)==len(haccp)-1
    assert all(x['match_policy']=='front_ocr_or_barcode' for x in public if x['review_method']=='automated_public_record')
    before=json.loads((ROOT/'.local/catalog/expansion/budget_before_checks.json').read_text(encoding='utf-8'));assert before['generation_attempts']==health['budget']['generation_attempts']
    checks.append('live server exposes expanded metadata and unchanged Gemini attempt ledger')
    result={'created_at':datetime.now(timezone.utc).isoformat(),'passed':True,'checks':checks,'total_products':len(products),'haccp_products':len(haccp),'verified_barcodes':len(all_codes),'profile_decisions_checked':len(haccp)*len(ALLERGENS),'cases':cases,'gemini_attempts_before':before['generation_attempts'],'gemini_attempts_after':health['budget']['generation_attempts'],'new_gemini_calls':0,'seconds':round(time.perf_counter()-start,3),'scope':'metadata consistency and mocked OCR routing; no current-package human verification or camera/TalkBack accuracy measurement'}
    (ROOT/'experiments/haccp_expansion/checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ['cases','checks']},ensure_ascii=False))

if __name__=='__main__':main()
