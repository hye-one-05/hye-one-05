"""Offline service regression on public development images, no new generation."""
import io,json,sys
from pathlib import Path
from unittest.mock import patch
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.shopping import analyze,describe_facts
from eyes.personalization import Profile
from eyes.camera_guidance import inspect_frame
from eyes.budget import summary

def main():
    before=summary()['generation_attempts'];checks=[];outputs={}
    profile=Profile(allergens=['우유','땅콩'],avoid_ingredients=['팜유'],sugar_limit_g_per_100g=10)
    front=json.loads((ROOT/'data/manifests/front_auto_demos.json').read_text(encoding='utf-8'))[0]
    label=(ROOT/'data/raw/official_pages/S001.png').read_bytes()
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('Offline regression cannot generate')):
        initial,facts=analyze((ROOT/front['image_path']).read_bytes(),profile)
        assert initial['source_mode']=='catalog'
        follow,facts=analyze(label,profile,facts)
        assert follow['source_mode']=='label' and follow['label_only'] and follow['merge_blocked']
        assert next(x['decision'] for x in follow['allergen_results'] if x['allergen']=='우유')=='CONTAINS'
        assert follow['label_check']['ocr_lines'] and all(e['status']!='CATALOG_SUPPORTED' for e in follow['evidence'])
        checks.append('unlinked public label delivers actual photo-supported milk warning without catalog facts')
        changed=describe_facts(facts,Profile(allergens=['땅콩']))
        assert len(changed['allergen_results'])==1 and changed['allergen_results'][0]['allergen']=='땅콩'
        assert changed['label_check']['image_id']==follow['label_check']['image_id']
        checks.append('profile reanalysis retains the current photo OCR and does not rerun generation')
        outputs['initial']=initial;outputs['additional']=follow;outputs['changed']=changed
        image=Image.open(io.BytesIO(label)).convert('RGB');image.thumbnail((960,960));out=io.BytesIO();image.save(out,format='JPEG',quality=85)
        local=inspect_frame(out.getvalue(),True)
        assert local['engine']=='local-ocr' and local['text_lines']>0
        assert 'allergen_results' not in local
        outputs['actual_local_framing']=local
        checks.append('actual CPU OCR reads public label framing; no food decision or transient OCR cache')
    after=summary()['generation_attempts'];assert after==before
    folder=ROOT/'experiments/label_guidance';folder.mkdir(exist_ok=True)
    (folder/'offline.json').write_text(json.dumps({'passed':True,'checks':checks,'generation_attempts_before':before,'generation_attempts_after':after,
        'new_gemini_calls':0,'scope':'public development images and previously cached VLM outputs; no new blind experiment, real camera or safety validation','outputs':outputs},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':True,'checks':len(checks),'new_gemini_calls':after-before,'framing':local},ensure_ascii=False))

if __name__=='__main__':main()
