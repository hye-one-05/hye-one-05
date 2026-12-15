"""Execution labels never infer VLM use from a display default or food claim."""
import copy,io,json,sys,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from PIL import Image
from fastapi.testclient import TestClient
import app as api
from eyes import accounts,admin_store,public_demo
from eyes.analysis_progress import ProgressStore
from eyes.processing_provenance import vlm_processing


def fact(*,cached=False):
    line={'id':'L1','text':'우유 함유','confidence':.99,'polygon':[[0,0],[100,0],[100,20],[0,20]]}
    return {'image_id':'image-one','image_meta':{'size':[200,180]},'model':'gemini-test','model_version':'gemini-test-v1',
            'observation':{'allergen_label_status':'readable'},'raw_response':{'candidates':[{'content':{}}]},
            'cache_hit':cached,'ocr':{'lines':[line]},'verified':{'values':{},'allergens':[],'sugar':None,
                'evidence':[{'field':'allergen','status':'OCR_SUPPORTED','image_id':'image-one','lines':[copy.deepcopy(line)]}]}}


class ProcessingProvenanceTests(unittest.TestCase):
    def test_default_model_name_without_actual_vlm_trace_never_claims_usage(self):
        for value in ({},{'model':'gemini-test'},{'model':'gemini-test','cache_hit':True},
                      {'model':'gemini-test','observation':{'value':'a'}},{'vlm_processing':{'status':'live'}}):
            with self.subTest(value=value):
                result=vlm_processing([value]);self.assertEqual(result['status'],'not_used')
                self.assertEqual(result['roles'],[]);self.assertIsNone(result['model'])

    def test_primary_live_cached_and_reused_versions_are_explicit(self):
        live=vlm_processing([fact()]);self.assertEqual(live['status'],'live')
        self.assertEqual(live['model'],'gemini-test-v1');self.assertEqual(live['roles'],['label_extraction'])
        self.assertTrue(live['ocr_verified'])
        self.assertEqual(vlm_processing([fact(cached=True)])['status'],'cached')
        self.assertEqual(vlm_processing([fact()],reused=True)['status'],'cached')

    def test_cached_primary_with_failed_new_roi_is_not_fresh_label_extraction(self):
        value=fact();value['request_latency_seconds']=3.5;value['region_recovery']={'status':'provider_unavailable','physical_calls':1}
        result=vlm_processing([value]);self.assertEqual(result['status'],'cached')
        self.assertEqual(result['roles'],['label_extraction']);self.assertEqual(result['unavailable_roles'],['label_region_selection'])

    def test_region_only_and_front_only_need_successful_explicit_model(self):
        value={'region_recovery':{'status':'complete','model':'gemini-roi','cache_hit':False,'plan':{'regions':[]}}}
        self.assertEqual(vlm_processing([value])['roles'],['label_region_selection'])
        self.assertFalse(vlm_processing([value])['ocr_verified'])
        value={'front_vision':{'status':'complete','model':'gemini-front','cache_hit':True,'physical_calls':0}}
        result=vlm_processing([value]);self.assertEqual(result['status'],'cached');self.assertEqual(result['roles'],['front_candidate_support'])
        del value['front_vision']['model'];self.assertEqual(vlm_processing([value])['status'],'not_used')

    def test_failed_front_and_local_fallback_do_not_claim_successful_vlm_roles(self):
        value=fact();value.update(model='local-ocr-rules',fallback_used=True,fallback_reason='provider_unavailable',provider_model='gemini-test')
        result=vlm_processing([value]);self.assertEqual(result['status'],'unavailable');self.assertEqual(result['roles'],[])
        self.assertTrue(result['ocr_verified']);self.assertIsNone(result['model'])
        result=vlm_processing([{'front_vision':{'status':'unavailable','model':'gemini-test'}}])
        self.assertEqual(result['status'],'unavailable');self.assertEqual(result['roles'],[])
        self.assertEqual(result['unavailable_roles'],['front_candidate_support']);self.assertEqual(result['models'],[])

    def test_partial_success_retains_actual_roles_and_separate_failure(self):
        value=fact();value['front_vision']={'status':'not_cached'}
        result=vlm_processing([value]);self.assertEqual(result['status'],'live')
        self.assertEqual(result['roles'],['label_extraction']);self.assertEqual(result['unavailable_roles'],['front_candidate_support'])

    def test_ocr_support_requires_actual_image_and_source_line_not_catalog_or_claim(self):
        for change in ('status','image','quote','source','empty'):
            value=fact()
            if change=='status':value['verified']['evidence'][0]['status']='CATALOG_SUPPORTED'
            if change=='image':value['verified']['evidence'][0]['image_id']='other'
            if change=='quote':value['verified']['evidence'][0]['lines'][0]['text']='VLM only quote'
            if change=='source':value['ocr']['lines']=[]
            if change=='empty':value['verified']['evidence'][0]['lines']=[]
            self.assertFalse(vlm_processing([value])['ocr_verified'],change)
        value=fact();value['verified']['evidence'].append({'status':'UNSUPPORTED','image_id':'image-one','lines':[]})
        self.assertTrue(vlm_processing([value])['ocr_verified'])

    def test_multiple_products_withheld_evidence_is_not_ocr_verified(self):
        value=fact();value['verified']['evidence'][0].update(status='UNSUPPORTED',support_method='multiple_products_hold')
        value['region_recovery']={'status':'multiple_products','model':'gemini-test','cache_hit':False,'plan':{'regions':[],'multiple_products':True}}
        result=vlm_processing([value]);self.assertFalse(result['ocr_verified'])
        self.assertEqual(result['roles'],['label_extraction','label_region_selection'])

    def test_multi_image_earlier_success_is_cached_and_distinct_models_are_retained(self):
        first=fact();second=fact(cached=True);second['model_version']='gemini-new-version'
        result=vlm_processing([first,second]);self.assertEqual(result['status'],'cached')
        self.assertIsNone(result['model']);self.assertEqual(result['models'],['gemini-test-v1','gemini-new-version'])
        second['cache_hit']=False;self.assertEqual(vlm_processing([first,second])['status'],'live')

    def test_public_label_and_db_replays_are_historical_and_data_is_unchanged(self):
        for sid,role in [('replay-s001',['label_extraction']),('replay-nacho-db',[])]:
            value=public_demo.fact(sid);original=copy.deepcopy(value)
            result=vlm_processing([value]);self.assertEqual(result['status'],'stored_replay');self.assertEqual(result['roles'],role)
            if not role:self.assertIsNone(result['model']);self.assertFalse(result['ocr_verified'])
            self.assertEqual(value,original)

    def test_blocked_photo_merge_does_not_credit_discarded_previous_model_or_ocr(self):
        current={'image_id':'new-ocr-only','ocr':{'lines':[]},'verified':{'evidence':[]}}
        for flag in ('label_only','merge_blocked'):
            result=api.analysis_response({flag:True,'speech':'current photo only'},[fact(),current])
            self.assertEqual(result['vlm_processing']['status'],'not_used')
            self.assertFalse(result['vlm_processing']['ocr_verified'])


class ProcessingProvenanceApiTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        for guard in (patch.object(accounts,'LOCAL',Path(self.folder.name)),patch.object(admin_store,'LOCAL',Path(self.folder.name)),
                      patch.object(api,'_sessions',{}),patch.object(api,'_ended_guests',{}),patch.object(api,'summary',return_value={}),
                      patch.object(api,'analysis_progress',ProgressStore()),patch.object(api.admin_store,'record_analysis',return_value=None),
                      patch.object(api.public_demo,'ocr_status',return_value={'missing_modules':[],'ready':True}),
                      patch('eyes.gemini.request_json',side_effect=AssertionError('No API')),patch('eyes.ocr._load_engine',side_effect=AssertionError('No OCR'))):
            guard.start();self.addCleanup(guard.stop)
        self.client=TestClient(api.app);self.headers={'X-Eyes-Guest':'a'*32}
        image=io.BytesIO();Image.new('RGB',(200,180),'blue').save(image,'PNG');self.photo=image.getvalue()

    def upload(self,rid=None):
        fields={'profile':'{}','vlm_processing':'{"status":"live","model":"spoofed"}'}
        if rid:fields['request_id']=rid
        return self.client.post('/api/analyze',headers=self.headers,data=fields,files={'image':('photo.png',self.photo,'image/png')})

    def test_upload_and_progress_copy_use_facts_and_ignore_request_or_display_defaults(self):
        rid=uuid.uuid4().hex;value=fact()
        answer={'analysis_id':uuid.uuid4().hex,'speech':'unchanged warning','model':'fake-display-default','vlm_processing':{'model':'spoofed'}}
        with patch.object(api,'analyze',return_value=(answer,[value])):
            response=self.upload(rid);self.assertEqual(response.status_code,200,response.text)
            result=response.json();self.assertEqual(result['vlm_processing']['model'],'gemini-test-v1')
            self.assertEqual(result['speech'],'unchanged warning')
            progress=self.client.get('/api/analysis-progress/'+rid,headers=self.headers).json()
            self.assertEqual(progress['result']['vlm_processing'],result['vlm_processing'])
            self.assertEqual(self.upload(rid).json()['vlm_processing'],result['vlm_processing'])
        with patch.object(api,'analyze',return_value=({'analysis_id':uuid.uuid4().hex,'model':'gemini-test'},[{'image_id':'ocr-only','image_meta':{'size':[200,180]}}])):
            self.assertEqual(self.upload().json()['vlm_processing']['status'],'not_used')

    def test_rephrase_confirm_and_legacy_restart_derive_reused_metadata(self):
        identifier=uuid.uuid4().hex;value=fact();value['is_capture_request']=True
        api.remember_session(identifier,[value],[self.photo],owner='guest:'+'a'*32)
        described={'speech':'warning','source_mode':'capture_request','model':'gemini-default'}
        with patch.object(api,'describe_facts',return_value=copy.deepcopy(described)):
            response=self.client.post('/api/rephrase',headers=self.headers,json={'analysis_id':identifier,'profile':{}})
            self.assertEqual(response.json()['vlm_processing']['status'],'cached')
            response=self.client.post('/api/restart-from-image',headers=self.headers,json={'analysis_id':identifier,'image_index':0,'profile':{}})
            self.assertEqual(response.json()['vlm_processing']['status'],'cached')
        with patch('eyes.shopping.confirm_front',return_value=(copy.deepcopy(described),[copy.deepcopy(value)])):
            response=self.client.post('/api/confirm-product',headers=self.headers,json={'analysis_id':identifier,'product_id':'candidate','profile':{},'vlm_processing':{'status':'live'}})
            self.assertEqual(response.json()['vlm_processing']['status'],'cached')

    def test_explicit_full_restart_new_trace_is_attached_before_tracking(self):
        identifier=uuid.uuid4().hex;value={'image_id':'front','image_meta':{'size':[200,180]},'is_capture_request':True,'catalog_lookup':{'front_scan_deferred':True}}
        api.remember_session(identifier,[value],[self.photo],owner='guest:'+'a'*32)
        new=fact();new['front_vision']={'status':'unavailable'};rid=uuid.uuid4().hex
        with patch.object(api,'analyze',return_value=({'analysis_id':uuid.uuid4().hex,'speech':'warning'},[new])):
            response=self.client.post('/api/restart-from-image',headers=self.headers,json={'analysis_id':identifier,'image_index':0,'profile':{},'front_mode':'full','request_id':rid})
        self.assertEqual(response.status_code,200,response.text);trace=response.json()['vlm_processing']
        self.assertEqual(trace['status'],'live');self.assertEqual(trace['unavailable_roles'],['front_candidate_support'])
        state=self.client.get('/api/analysis-progress/'+rid,headers=self.headers).json()
        self.assertEqual(state['result']['vlm_processing'],trace)

    def test_stored_label_and_direct_db_selection_keep_historical_or_neutral_roles(self):
        for sid,roles in [('replay-s001',['label_extraction']),('replay-nacho-db',[])]:
            rid=uuid.uuid4().hex
            response=self.client.post('/api/analyze-sample',headers=self.headers,json={'sample_id':sid,'profile':{},'request_id':rid})
            self.assertEqual(response.status_code,200,response.text);result=response.json()
            self.assertEqual(result['vlm_processing']['status'],'stored_replay');self.assertEqual(result['vlm_processing']['roles'],roles)
            progress=self.client.get('/api/analysis-progress/'+rid,headers=self.headers).json()
            self.assertEqual(progress['result']['vlm_processing'],result['vlm_processing'])
            response=self.client.post('/api/rephrase',headers=self.headers,json={'analysis_id':result['analysis_id'],'profile':{'allergens':['우유']}})
            self.assertEqual(response.json()['vlm_processing']['status'],'stored_replay')


if __name__=='__main__':unittest.main()
