"""Quick upload and explicit full retry share owned RAM photos and request tracking."""
import copy,io,json,sys,tempfile,threading,unittest,uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
import app as api
from eyes import accounts,admin_store,front_vision,product_db,shopping
from eyes.analysis_progress import ProgressStore,emit
from eyes.privacy import _persistent


def reading(*texts):
    return {'engine':'synthetic-front','cache_hit':False,'lines':[
        {'id':str(i),'text':text,'confidence':.99,'polygon':[[10,10+25*i],[220,10+25*i],[220,30+25*i],[10,30+25*i]]}
        for i,text in enumerate(texts)]}


class FrontSearchApiTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        folder=self.stack.enter_context(tempfile.TemporaryDirectory());self.local=Path(folder)
        self.stack.enter_context(patch.object(accounts,'LOCAL',self.local))
        self.stack.enter_context(patch.object(admin_store,'LOCAL',self.local))
        self.stack.enter_context(patch.object(api,'_sessions',{}));self.stack.enter_context(patch.object(api,'_ended_guests',{}))
        self.stack.enter_context(patch.object(api,'analysis_progress',ProgressStore()))
        self.stack.enter_context(patch.object(api,'summary',return_value={}))
        self.stack.enter_context(patch.object(admin_store,'record_analysis',return_value=None))
        self.stack.enter_context(patch.object(api.public_demo,'ocr_status',return_value={'ready':True,'missing_modules':[]}))
        self.p=next(p for p in product_db.load_products() if p.name=='포카칩오리지널')
        self.p.source.retrieved_at=datetime.now(timezone.utc)
        self.stack.enter_context(patch.object(product_db,'load_products',return_value=[self.p]))
        self.stack.enter_context(patch.object(shopping,'read_image',return_value=reading(self.p.name)))
        self.whole=self.stack.enter_context(patch.object(shopping,'read_front_image',return_value=reading(self.p.quantity)))
        self.stack.enter_context(patch.object(shopping,'read_front_quantities',return_value=reading()))
        self.stack.enter_context(patch.object(shopping,'read_front_brand_region',return_value={**reading(),'attempted':False}))
        self.stack.enter_context(patch.object(shopping,'decode_barcodes',return_value=[]))
        self.stack.enter_context(patch('eyes.ocr._load_engine',side_effect=AssertionError('no new OCR')))
        self.stack.enter_context(patch('eyes.gemini.request_json',side_effect=AssertionError('no API')))
        self.stack.enter_context(patch('eyes.pipeline.extract_image',side_effect=AssertionError('no label model')))
        self.stack.enter_context(patch.object(front_vision,'extract_front',side_effect=AssertionError('no front model needed')))
        self.seen=[]
        def observe(data,profile,previous=None,**kwargs):
            self.seen.append({'data':data,'previous':previous,'mode':kwargs.get('front_mode'),
                              'visual_front':front_vision.enabled_for_request(),'persistent':_persistent.get()})
            return shopping.analyze(data,profile,previous,**kwargs)
        self.analyze=self.stack.enter_context(patch.object(api,'analyze',side_effect=observe))
        self.client=TestClient(api.app);self.headers={'X-Eyes-Guest':'a'*32}
        image=io.BytesIO();Image.new('RGB',(240,180),'blue').save(image,'PNG');self.photo=image.getvalue()
        self.initial_files=self.disk_snapshot()

    def disk_snapshot(self):return {path.relative_to(self.local).as_posix():path.read_bytes() for path in self.local.rglob('*') if path.is_file()}

    def upload(self,mode='quick',rid=None,**extra):
        data={'profile':json.dumps({'allergens':['우유','땅콩']}),**extra}
        if mode is not None:data['front_mode']=mode
        if rid:data['request_id']=rid
        return self.client.post('/api/analyze',headers=self.headers,data=data,files={'image':('front.png',self.photo,'image/png')})

    def pending(self):
        response=self.upload(rid=uuid.uuid4().hex);self.assertEqual(response.status_code,200,response.text)
        self.assertTrue(response.json()['front_scan_deferred']);return response.json()

    def restart(self,analysis_id,rid=None,mode='full',**extra):
        payload={'analysis_id':analysis_id,'image_index':0,'profile':{'allergens':['우유','땅콩']},**extra}
        if mode is not None:payload['front_mode']=mode
        if rid:payload['request_id']=rid
        return self.client.post('/api/restart-from-image',headers=self.headers,json=payload)

    def test_quick_form_reaches_shopping_and_defers_ocr_without_food_facts(self):
        result=self.pending();self.whole.assert_not_called()
        self.assertEqual(self.seen[0]['mode'],'quick');self.assertFalse(self.seen[0]['persistent'])
        self.assertIsNone(self.seen[0]['previous']);self.assertEqual(result['evidence'],[])
        self.assertTrue(all(row['decision']=='UNKNOWN' for row in result['allergen_results']))
        self.assertEqual(self.disk_snapshot(),self.initial_files)

    def test_omitted_upload_mode_keeps_full_default_and_invalid_mode_is_rejected(self):
        response=self.upload(mode=None);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.seen[-1]['mode'],'full');self.assertEqual(response.json()['source_mode'],'catalog')
        self.whole.assert_called_once();count=self.analyze.call_count
        self.assertEqual(self.upload(mode='invalid').status_code,422);self.assertEqual(self.analyze.call_count,count)

    def test_upload_idempotence_and_mode_bound_request_id(self):
        rid=uuid.uuid4().hex;first=self.upload(rid=rid);second=self.upload(rid=rid)
        self.assertEqual(first.json(),second.json());self.assertEqual(self.analyze.call_count,1)
        self.assertEqual(self.upload(mode='full',rid=rid).status_code,409);self.assertEqual(self.analyze.call_count,1)

    def test_full_restart_reanalyzes_only_owned_ram_photo_and_duplicate_recovers_result(self):
        pending=self.pending();source=copy.deepcopy(api._sessions[pending['analysis_id']]);rid=uuid.uuid4().hex
        response=self.restart(pending['analysis_id'],rid);self.assertEqual(response.status_code,200,response.text)
        result=response.json();self.assertEqual(result['source_mode'],'catalog');self.assertEqual(result['front_scan_mode'],'full')
        self.assertFalse(result['front_scan_deferred']);self.assertEqual(len(result['images']),1)
        seen=self.seen[-1];self.assertEqual(seen['data'],source['images'][0]);self.assertIsNone(seen['previous'])
        self.assertEqual(seen['mode'],'full');self.assertTrue(seen['visual_front']);self.assertFalse(seen['persistent'])
        self.assertEqual(api._sessions[pending['analysis_id']],source);count=self.analyze.call_count
        self.assertEqual(self.restart(pending['analysis_id'],rid).json(),result);self.assertEqual(self.analyze.call_count,count)
        state=self.client.get('/api/analysis-progress/'+rid,headers=self.headers).json()
        self.assertEqual(state['state'],'complete');self.assertEqual(state['result'],result)
        self.assertEqual(self.disk_snapshot(),self.initial_files)

    def test_full_requires_valid_request_id_and_only_full_is_supported_on_restart(self):
        pending=self.pending();count=self.analyze.call_count
        self.assertEqual(self.restart(pending['analysis_id']).status_code,400)
        self.assertEqual(self.restart(pending['analysis_id'],'bad').status_code,422)
        self.assertEqual(self.restart(pending['analysis_id'],uuid.uuid4().hex,mode='quick').status_code,422)
        self.assertEqual(self.analyze.call_count,count)

    def test_full_rejects_confirmed_nondeferred_two_photo_and_replay_sessions(self):
        pending=self.pending();source=api._sessions[pending['analysis_id']];original=copy.deepcopy(source['facts'])
        changes=[lambda f:f[0].update(is_capture_request=False,catalog_record={'id':'confirmed'}),
                 lambda f:f[0]['catalog_lookup'].update(front_scan_deferred=False),
                 lambda f:f.append(copy.deepcopy(f[0])),
                 lambda f:f[0].update(public_demo_id='stored-db-001')]
        count=self.analyze.call_count
        for change in changes:
            source['facts']=copy.deepcopy(original);change(source['facts'])
            with patch.object(api.public_demo,'is_replay',return_value=bool(source['facts'][0].get('public_demo_id'))):
                response=self.restart(pending['analysis_id'],uuid.uuid4().hex)
            self.assertEqual(response.status_code,400,response.text)
        self.assertEqual(self.analyze.call_count,count)

    def test_full_checks_photo_owner_expiry_and_image_index_before_analysis(self):
        pending=self.pending();count=self.analyze.call_count
        payload={'analysis_id':pending['analysis_id'],'image_index':0,'profile':{},'front_mode':'full','request_id':uuid.uuid4().hex}
        response=self.client.post('/api/restart-from-image',headers={'X-Eyes-Guest':'b'*32},json=payload)
        self.assertEqual(response.status_code,404)
        self.assertEqual(self.restart(pending['analysis_id'],uuid.uuid4().hex,image_index=1).status_code,404)
        api._sessions[pending['analysis_id']]['at']=0
        self.assertEqual(self.restart(pending['analysis_id'],uuid.uuid4().hex).status_code,404)
        self.assertEqual(self.analyze.call_count,count)

    def test_restart_request_id_is_bound_to_source_analysis_and_profile(self):
        first=self.pending();second=self.pending();rid=uuid.uuid4().hex
        self.assertEqual(self.restart(first['analysis_id'],rid).status_code,200);count=self.analyze.call_count
        self.assertEqual(self.restart(second['analysis_id'],rid).status_code,409)
        self.assertEqual(self.restart(first['analysis_id'],rid,profile={'allergens':['밀']}).status_code,409)
        self.assertEqual(self.analyze.call_count,count)

    def test_full_failure_is_tracked_and_never_retried_by_duplicate(self):
        pending=self.pending();rid=uuid.uuid4().hex
        with patch.object(api,'analyze',side_effect=HTTPException(429,'이번 한도를 확인해 주세요.')) as analyze:
            self.assertEqual(self.restart(pending['analysis_id'],rid).status_code,429)
            self.assertEqual(self.restart(pending['analysis_id'],rid).status_code,429);analyze.assert_called_once()
        state=self.client.get('/api/analysis-progress/'+rid,headers=self.headers).json()
        self.assertEqual(state['state'],'failed');self.assertEqual(state['status_code'],429)

    def test_running_full_duplicate_is_rejected_while_progress_remains_available(self):
        pending=self.pending();rid=uuid.uuid4().hex;entered=threading.Event();release=threading.Event()
        def slow(*args):
            emit('detail');entered.set();self.assertTrue(release.wait(5));return {'analysis_id':'full-fixture'}
        with patch.object(api,'run_analysis',side_effect=slow) as run,ThreadPoolExecutor() as pool:
            task=pool.submit(self.restart,pending['analysis_id'],rid)
            try:
                self.assertTrue(entered.wait(5));self.assertEqual(self.restart(pending['analysis_id'],rid).status_code,409)
                state=self.client.get('/api/analysis-progress/'+rid,headers=self.headers).json()
                self.assertEqual(state['state'],'running');self.assertEqual(state['phase'],'detail');run.assert_called_once()
            finally:release.set()
            self.assertEqual(task.result().status_code,200)

    def test_rephrase_and_legacy_restart_keep_deferred_option_without_new_analysis(self):
        pending=self.pending();count=self.analyze.call_count
        response=self.client.post('/api/rephrase',headers=self.headers,json={'analysis_id':pending['analysis_id'],'profile':{'allergens':['밀']}})
        self.assertEqual(response.status_code,200,response.text);self.assertTrue(response.json()['front_scan_deferred'])
        response=self.restart(pending['analysis_id'],mode=None);self.assertEqual(response.status_code,200,response.text)
        self.assertTrue(response.json()['front_scan_deferred']);self.assertEqual(self.analyze.call_count,count)
        self.whole.assert_not_called()


if __name__=='__main__':unittest.main()
