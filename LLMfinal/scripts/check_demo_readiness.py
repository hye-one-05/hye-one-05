"""Exercise public examples and one synthetic unreadable frame, cloud disabled."""
import io,json,os,sys,time
from pathlib import Path
from unittest.mock import patch
os.environ['EYES_OFFLINE_DEMO']='1';os.environ['HF_HUB_OFFLINE']='1';os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT))
from PIL import Image
import app
from eyes import config
from eyes.budget import summary
from eyes.personalization import Profile
from eyes.demo_runtime import preflight


def main():
    ready=preflight();before=summary()['generation_attempts'];checks=[];outputs={};started=time.perf_counter()
    profile=Profile(allergens=['우유','땅콩','복숭아'])
    def sample(id,view='full',previous=None):
        row=app.get_sample(id);data=(ROOT/row['image_path' if view=='full' else 'partial_image_path']).read_bytes()
        return app.run_analysis(data,profile,previous)
    inputs=ROOT/'.local/demo_inputs';inputs.mkdir(parents=True,exist_ok=True)
    buffer=io.BytesIO();Image.new('RGB',(640,480),'#777777').save(buffer,format='PNG');blank=buffer.getvalue();(inputs/'unreadable.png').write_bytes(blank)
    if not ready['ready']:raise RuntimeError('Preflight assets are missing.')
    with patch('eyes.gemini.load_gemini_api_key',side_effect=AssertionError('No key access during offline rehearsal')),patch('eyes.gemini.urllib.request.build_opener',side_effect=AssertionError('No external network during offline rehearsal')):
        assert config.api_mode()=='cache';checks.append('offline generation disabled before credentials and network')
        known=sample('C001');assert known['source_mode']=='catalog';assert any(x['allergen']=='땅콩' and x['decision']=='CONTAINS' for x in known['allergen_results']);outputs['db_product']=known;checks.append('C001 catalog result includes peanut for a virtual profile')
        front=sample('F001');assert front['source_mode']=='catalog';assert any(x['allergen']=='우유' and x['decision']=='CONTAINS' for x in front['allergen_results']);outputs['front_product']=front;checks.append('F001 public front is automatically matched by actual local OCR/catalog')
        label=sample('S001');assert label['source_mode']=='label' and label['cache_hit'];outputs['cached_label']=label;checks.append('public S001 label uses stored VLM response and current OCR/evidence rules')
        unknown=app.run_analysis(blank,profile,None);assert unknown['source_mode']=='capture_request' and all(x['decision']=='UNKNOWN' for x in unknown['allergen_results']);outputs['unreadable']=unknown;checks.append('synthetic unreadable photo requests label without invented food facts')
        extra=sample('S001',previous=unknown['analysis_id']);assert extra['source_mode']=='label' and len(extra['images'])==2 and extra['label_check']['ocr_lines'];outputs['recaptured_label']=extra;checks.append('additional public label reaches a verified photo-only explanation')
        try:app.run_analysis(blank,profile,known['analysis_id'])
        except app.HTTPException as e:assert e.status_code==400 and '기존 결과는 유지' in e.detail
        else:raise AssertionError('Unreadable additional photo must fail')
        assert app.retrieve_session(known['analysis_id'])['facts'];checks.append('unreadable additional photo preserves prior result')
        cached_ids=[]
        for row in app.samples():
            row_result=sample(row['id'],row['default_view']);cached_ids.append({'id':row['id'],'source_mode':row_result['source_mode'],'cache_hit':row_result['cache_hit']})
        checks.append('all listed public examples complete with cloud requests blocked')
    after=summary()['generation_attempts'];assert after==before
    directory=ROOT/'experiments/demo_readiness';directory.mkdir(parents=True,exist_ok=True)
    record={'passed':True,'build_id':app.BUILD_ID,'checks':checks,'preflight':ready,'examples':cached_ids,'outputs':outputs,'wall_seconds':round(time.perf_counter()-started,3),'before_generation_attempts':before,'after_generation_attempts':after,'new_model_calls':after-before,'scope':'Actual CPU OCR/catalog/cached VLM service paths, public example images and a synthetic unreadable frame; virtual profile. Not physical camera, actual audio, human gold, or independent accuracy.'}
    (directory/'service_paths.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':True,'checks':len(checks),'examples':len(cached_ids),'new_model_calls':after-before}))


if __name__=='__main__':main()
