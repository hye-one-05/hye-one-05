"""Actual local routing on public/cached images, no cloud or human assertions."""
import hashlib,io,json,sys
from pathlib import Path
from unittest.mock import patch
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT))
from eyes import shopping,pipeline
from eyes.personalization import Profile
from eyes.budget import summary
import app

def main():
    profile=Profile(allergens=['우유','땅콩','밀'],sugar_limit_g_per_100g=10);before=summary()['generation_attempts'];checks=[];outputs={}
    first=json.loads((ROOT/'data/manifests/front_auto_demos.json').read_text(encoding='utf-8'))[0]
    front=(ROOT/first['image_path']).read_bytes();label=(ROOT/'data/raw/official_pages/S005.png').read_bytes()
    stream=io.BytesIO();Image.new('RGB',(640,480),'#777777').save(stream,format='PNG');blank=stream.getvalue()
    with patch('eyes.gemini.request_json',side_effect=AssertionError('No journey API calls')),patch('eyes.baselines.request_json',side_effect=AssertionError('No journey API calls')):
        known,facts=shopping.analyze(front,profile,allow_generation=False)
        assert known['source_mode']=='catalog' and known['catalog_lookup']['status']=='matched'
        checks.append('public registered front reaches DB-backed explanation and current-label request');outputs['registered_front']=known
        unknown,unknown_facts=shopping.analyze(blank,profile,allow_generation=False)
        assert unknown['source_mode']=='capture_request' and all(x['decision']=='UNKNOWN' for x in unknown['allergen_results'])
        checks.append('unknown synthetic frame requests actual label without inventing food facts')
        follow,follow_facts=shopping.analyze(label,profile,unknown_facts,allow_generation=False)
        assert follow['source_mode']=='label' and follow['label_check']['ocr_lines'] and len(follow_facts)==2
        checks.append('unknown frame followed by public label reaches current OCR/verified personalized result');outputs['unknown_then_label']=follow
        try:shopping.analyze(blank,profile,facts,allow_generation=False)
        except ValueError as error:assert '기존 결과는 유지' in str(error)
        else:raise AssertionError('Unreadable extra must request retake')
        assert len(facts)==1
        checks.append('unreadable additional frame requests specific recapture and preserves previous facts')
        initial=app.run_analysis(front,profile,None)
        added=app.run_analysis((ROOT/'data/raw/official_pages/S001.png').read_bytes(),profile,initial['analysis_id'])
        replaced=app.run_analysis((ROOT/'data/raw/official_pages/S002.png').read_bytes(),profile,added['analysis_id'],replace_additional=True)
        assert len(replaced['images'])==2 and replaced['images'][0]==initial['images'][0]
        assert replaced['images'][1]['image_id']!=added['images'][1]['image_id']
        checks.append('actual cached-photo API retry replaces only last image and keeps first image')
        outputs['replacement']=replaced
    after=summary()['generation_attempts'];assert after==before
    target=ROOT/'experiments/service_verification/journeys.json'
    target.write_text(json.dumps({'passed':True,'checks':checks,'outputs':outputs,'new_api_calls':0,
        'scope':'public fronts/manufacturer screenshots plus synthetic unknown frame; real CPU OCR/routing and cached VLM facts; not physical camera, spoken audio or human gold'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':True,'checks':len(checks),'new_api_calls':0}))

if __name__=='__main__':main()
