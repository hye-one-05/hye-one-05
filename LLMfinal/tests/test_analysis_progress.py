from pathlib import Path
import sys,tempfile,threading,unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from fastapi import HTTPException
import app as webapp
from eyes.analysis_progress import ProgressStore,CapacityError,RequestConflict,tracking,emit
from eyes import accounts


class ProgressStoreTests(unittest.TestCase):
    def test_context_resets_and_nested_reporters_do_not_mix(self):
        a,b=[],[]
        emit('ocr')
        with tracking(a.append):
            emit('ocr')
            with tracking(b.append):emit('model')
            emit('evidence')
        emit('failed')
        self.assertEqual(a,['ocr','evidence']);self.assertEqual(b,['model'])

    def test_bound_owner_request_fingerprint_and_completed_deepcopy(self):
        store=ProgressStore();lease=store.begin('key','owner','digest')
        self.assertIsNone(store.begin('key','owner','digest'))
        with self.assertRaises(KeyError):store.get('key','other')
        with self.assertRaises(KeyError):store.begin('key','other','digest')
        with self.assertRaises(RequestConflict):store.begin('key','owner','changed')
        store.update('key',lease,'model');self.assertEqual(store.get('key','owner')['phase'],'model')
        result={'speech':['original']};store.finish('key',lease,result=result);result['speech'].append('bad')
        read=store.get('key','owner');read['result']['speech'].append('bad')
        self.assertEqual(store.get('key','owner')['result'],{'speech':['original']})
        self.assertNotIn('fingerprint',read);self.assertNotIn('owner',read);self.assertNotIn('lease',read)

    def test_expiry_and_capacity_never_discard_running_requests(self):
        now=[0];store=ProgressStore(ttl=10,capacity=1,clock=lambda:now[0]);lease=store.begin('key',None,'a')
        now[0]=100
        with self.assertRaises(CapacityError):store.begin('new',None,'b')
        store.finish('key',lease,result={});now[0]=109;self.assertEqual(store.get('key',None)['elapsed_seconds'],100)
        now[0]=110
        with self.assertRaises(KeyError):store.get('key',None)
        self.assertTrue(store.begin('new',None,'b'))

    def test_old_worker_cannot_write_a_reused_key_after_logout(self):
        store=ProgressStore();old=store.begin('same','old','a');store.forget_owner('old')
        fresh=store.begin('same','new','a');store.update('same',old,'model');store.finish('same',old,result={'private':'old'})
        self.assertEqual(store.get('same','new')['state'],'running')
        store.finish('same',fresh,result={'public':'new'});self.assertEqual(store.get('same','new')['result'],{'public':'new'})


class ProgressApiTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.local=patch.object(accounts,'LOCAL',Path(self.folder.name));self.local.start()
        self.store=ProgressStore();self.store_patch=patch.object(webapp,'analysis_progress',self.store);self.store_patch.start();self.client=TestClient(webapp.app)
        self.id='a'*32
    def tearDown(self):self.store_patch.stop();self.local.stop();self.folder.cleanup()
    def post(self,client=None,request_id=None,**more):
        return (client or self.client).post('/api/analyze',files={'image':('photo.jpg',b'test fixture','image/jpeg')},data={'profile':'{"allergens":["우유"]}','request_id':request_id or self.id,**more})
    def test_live_phase_duplicate_rejection_and_result_recovery_only_run_once(self):
        entered,done=threading.Event(),threading.Event()
        def analyze(*args):
            emit('model');entered.set();self.assertTrue(done.wait(5));return {'analysis_id':'result','speech':'test'}
        with patch.object(webapp,'run_analysis',side_effect=analyze) as run:
            with ThreadPoolExecutor() as pool:
                task=pool.submit(self.post)
                try:
                    self.assertTrue(entered.wait(5));state=self.client.get('/api/analysis-progress/'+self.id)
                    self.assertEqual(state.json()['phase'],'model');self.assertEqual(state.headers['cache-control'],'no-store')
                    self.assertEqual(self.post().status_code,409);self.assertEqual(run.call_count,1)
                finally:done.set()
                original=task.result().json()
            self.assertEqual(self.post().json(),original)
            self.assertEqual(self.client.get('/api/analysis-progress/'+self.id).json()['result'],original);self.assertEqual(run.call_count,1)

    def test_fingerprint_changes_block_reuse_and_failures_do_not_rerun(self):
        with patch.object(webapp,'run_analysis',return_value={'analysis_id':'result'}) as run:
            self.assertEqual(self.post().status_code,200)
            self.assertEqual(self.post(previous_id='different').status_code,409);self.assertEqual(run.call_count,1)
        with patch.object(webapp,'run_analysis',side_effect=HTTPException(503,'모델 서버가 혼잡합니다.')) as run:
            self.assertEqual(self.post(request_id='b'*32).status_code,503)
            self.assertEqual(self.post(request_id='b'*32).status_code,503);self.assertEqual(run.call_count,1)
            self.assertEqual(self.client.get('/api/analysis-progress/'+'b'*32).json()['state'],'failed')

    def test_account_binding_logout_and_invalid_ids(self):
        self.client.post('/api/account/register',json={'username':'progress_tester','display_name':'시험','password':'local-test-password'})
        with patch.object(webapp,'run_analysis',return_value={'analysis_id':'private'}):self.assertEqual(self.post().status_code,200)
        outsider=TestClient(webapp.app)
        self.assertEqual(outsider.get('/api/analysis-progress/'+self.id).status_code,404)
        self.assertEqual(self.post(client=outsider).status_code,404)
        self.client.post('/api/account/logout');self.assertEqual(self.client.get('/api/analysis-progress/'+self.id).status_code,404)
        with patch.object(webapp,'run_analysis') as run:
            self.assertEqual(self.post(request_id='invalid').status_code,422);run.assert_not_called()

    def test_legacy_requests_and_sample_metadata_still_work(self):
        with patch.object(webapp,'run_analysis',return_value={'analysis_id':'result'}) as run:
            response=self.client.post('/api/analyze',files={'image':('a.jpg',b'fixture','image/jpeg')},data={'profile':'{}'})
            self.assertEqual(response.status_code,200);self.assertEqual(run.call_count,1)
        with tempfile.TemporaryDirectory() as folder:
            image=Path(folder)/'sample.jpg';image.write_bytes(b'fixture')
            row={'image_path':str(image),'partial_image_path':str(image),'source_type':'official_page_capture','source_url':'https://example.com'}
            with patch.object(webapp,'get_sample',return_value=row),patch.object(webapp,'run_analysis',return_value={'analysis_id':'sample'}):
                result=self.client.post('/api/analyze-sample',json={'sample_id':'test','view':'full','profile':{},'request_id':self.id}).json()
                self.assertEqual(result,self.client.get('/api/analysis-progress/'+self.id).json()['result'])
                self.assertIn('sample_source',result)

if __name__=='__main__':unittest.main()
