"""Pixel-level negative checks for the newly enrolled brand; no API calls."""
import ctypes,hashlib,io,json,os,sys,time
from contextlib import ExitStack
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
os.environ['EYES_OFFLINE_DEMO']='1';os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
from PIL import Image,ImageDraw
from eyes import shopping,ocr,front_latin
from eyes.personalization import Profile
from eyes.privacy import retention_scope
from eyes.budget import summary
from validate_performance import EmptyOCRCache,cache_hashes
from verify_current_service import dump,digest


def main():
    out=ROOT/'experiments/front_refine_v5/brand_controls';out.mkdir(parents=True,exist_ok=False)
    private=ROOT/'.local/front_refine_v5';private.mkdir(exist_ok=True)
    case=json.loads((ROOT/'experiments/front_auto_v2/dataset.json').read_text(encoding='utf-8'))[7]
    image=Image.open(ROOT/case['path']).convert('RGB')
    masks=[('brand_hidden',[190,140,315,211]),('quantity_hidden',[219,265,316,297]),('name_hidden',[219,217,316,251])]
    cases=[{'name':'original_control','path':case['path'],'image_sha256':case['image_sha256'],'must_abstain':False}]
    for name,box in masks:
        altered=image.copy();ImageDraw.Draw(altered).rectangle(box,fill='white')
        path=private/(name+'.png');altered.save(path)
        cases.append({'name':name,'path':path.relative_to(ROOT).as_posix(),'image_sha256':digest(path),'must_abstain':True,'occlusion_pixels':box})
    sources=[*sorted((ROOT/'src/eyes').glob('*.py')),ROOT/'data/products/identity_brands.json',Path(__file__)]
    hashes={p.relative_to(ROOT).as_posix():digest(p) for p in sources};dump(out/'frozen_config.json',{'cases':cases,'source_hashes':hashes,'scope':'Known-development source photo, deterministic synthetic masking, not independent/physical validation.'})
    budget=summary()['generation_attempts'];cache=cache_hashes();results=[]
    with retention_scope(False),ExitStack() as stack:
        for name in ['eyes.pipeline.extract_image','eyes.pipeline.generate_observation','eyes.gemini.request_json']:
            stack.enter_context(patch(name,side_effect=AssertionError('No external generation')))
        proxy=EmptyOCRCache(out/'empty_cache');stack.enter_context(patch.object(ocr,'LOCAL',proxy));stack.enter_context(patch.object(front_latin,'LOCAL',proxy))
        for c in cases:
            started=time.perf_counter();at=datetime.now(timezone.utc).isoformat();cpu=time.process_time()
            result,facts=shopping.analyze((ROOT/c['path']).read_bytes(),Profile(allergens=['우유','땅콩','밀']),allow_generation=False)
            actual=(facts[-1].get('catalog_record') or {}).get('id')
            correct=(not actual if c['must_abstain'] else actual==case['expected_id'])
            row={**c,'started_at_utc':at,'ended_at_utc':datetime.now(timezone.utc).isoformat(),'seconds':round(time.perf_counter()-started,4),'cpu_seconds':round(time.process_time()-cpu,4),'actual_id':actual,'passed':correct,'source_mode':result['source_mode'],'allergens':result['allergen_results'],'brand_proof':facts[-1]['catalog_lookup'].get('identity_evidence',{}).get('brand_proof')}
            results.append(row);dump(out/'results.json',results);print(json.dumps({'case':c['name'],'passed':correct,'id':actual,'seconds':row['seconds']},ensure_ascii=False),flush=True)
    integrity={'sources_unchanged':all(digest(ROOT/n)==sha for n,sha in hashes.items()),'cache_unchanged':cache==cache_hashes(),'new_api_calls':summary()['generation_attempts']-budget}
    dump(out/'summary.json',{'passed':all(r['passed'] for r in results),'results':results,'integrity':integrity})
    assert all(r['passed'] for r in results) and integrity['sources_unchanged'] and integrity['cache_unchanged'] and integrity['new_api_calls']==0

if __name__=='__main__':
    kernel=ctypes.windll.kernel32 if os.name=='nt' else None
    if kernel:kernel.SetThreadExecutionState(0x80000001)
    try:main()
    finally:
        if kernel:kernel.SetThreadExecutionState(0x80000000)
