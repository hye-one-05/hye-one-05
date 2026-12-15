import hashlib,importlib.util,io,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT))
from eyes import config,ocr,runtime
from eyes.demo_runtime import preflight,probe_server
from eyes.gemini import request_json
from fastapi.testclient import TestClient
import app


class OfflineDemoTests(unittest.TestCase):
    def setUp(self):
        admin_folder=tempfile.TemporaryDirectory()
        self.addCleanup(admin_folder.cleanup)
        admin_local=patch('eyes.admin_store.LOCAL',Path(admin_folder.name))
        admin_local.start()
        self.addCleanup(admin_local.stop)

    def test_public_replay_starts_without_ocr_modules_or_weights(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);folder=root/'data/public_demo';folder.mkdir(parents=True)
            for sid in ['replay-l002','replay-s001','replay-nacho-db']:
                (folder/(sid+'.json')).write_text('{}',encoding='utf-8')
            def installed(name):
                return None if name in ['paddle','paddleocr','numpy','cv2'] else object()
            with patch('eyes.demo_runtime.importlib.util.find_spec',side_effect=installed),patch('eyes.demo_runtime.missing_ocr_assets',return_value=['missing-model']):
                status=preflight(root,root,require_ocr=False)
            self.assertTrue(status['ready'])
            self.assertFalse(status['ocr_ready'])
            self.assertFalse(status['ocr_required_for_startup'])
            self.assertEqual(status['missing_examples'],[])

    def test_replay_startup_still_requires_its_core_dependencies(self):
        with tempfile.TemporaryDirectory() as directory,patch('eyes.demo_runtime.importlib.util.find_spec',return_value=None),patch('eyes.demo_runtime.missing_ocr_assets',return_value=[]):
            status=preflight(Path(directory),Path(directory),require_examples=False,require_ocr=False)
            self.assertFalse(status['ready'])
            self.assertIn('fastapi',status['missing_modules'])

    def test_laptop_service_does_not_require_optional_demo_photos(self):
        with tempfile.TemporaryDirectory() as d,patch('eyes.demo_runtime.importlib.util.find_spec',return_value=object()),patch('eyes.demo_runtime.missing_ocr_assets',return_value=[]):
            root=Path(d)
            self.assertTrue(preflight(root,root,require_examples=False)['ready'])
            self.assertFalse(preflight(root,root)['ready'])

    def test_offline_cannot_read_keys_reserve_budget_or_send_any_gemini_request(self):
        with patch.dict(os.environ,{'EYES_OFFLINE_DEMO':'1'}),patch('eyes.gemini.load_gemini_api_key') as key,patch('eyes.gemini.reserve') as reserve,patch('eyes.gemini.urllib.request.build_opener') as network:
            self.assertEqual(config.api_mode(),'cache')
            for route,body in [('models',None),('models/gemini-test:generateContent',{})]:
                with self.assertRaises(config.PaidApiDisabledError):request_json(route,body)
            key.assert_not_called();reserve.assert_not_called();network.assert_not_called()

    def test_offline_does_not_rewrite_the_confirmed_free_policy(self):
        with tempfile.TemporaryDirectory() as d,patch.object(config,'LOCAL',Path(d)),patch('eyes.credentials.load_gemini_api_key',return_value='fixture'):
            p=Path(d)/'runtime_policy.json';p.write_text(json.dumps({'api_mode':'free','free_tier_confirmed_by_user':True,'model':config.MODEL,'credential_sha256':hashlib.sha256(b'fixture').hexdigest()}))
            original=p.read_bytes()
            with patch.dict(os.environ,{'EYES_OFFLINE_DEMO':'1'}):self.assertEqual(config.api_mode(),'cache')
            with patch.dict(os.environ,{'EYES_OFFLINE_DEMO':'0'}):self.assertEqual(config.api_mode(),'free')
            self.assertEqual(p.read_bytes(),original)

    def test_uncached_label_api_has_a_specific_offline_message_without_generation(self):
        from PIL import Image
        image=io.BytesIO();Image.new('RGB',(80,80),'#809020').save(image,format='PNG')
        fake={'engine':'fixture','lines':[{'id':'L1','text':'원재료 우유 함유','confidence':.99,'polygon':[[0,0],[50,0],[50,20],[0,20]]}],'cache_hit':True}
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'EYES_OFFLINE_DEMO':'1'}),patch('eyes.pipeline.LOCAL',Path(d)),patch('eyes.shopping.read_image',return_value=fake),patch('eyes.product_db.lookup',return_value={'status':'not_found','product':None,'candidates':[],'method':None}),patch('eyes.pipeline.generate_observation') as generate:
            response=TestClient(app.app).post('/api/analyze',files={'image':('new.png',image.getvalue(),'image/png')},data={'profile':'{}'})
            self.assertEqual(response.status_code,403);self.assertIn('오프라인 시연',response.json()['detail']);generate.assert_not_called()

    def test_missing_models_fail_before_import_or_download(self):
        with tempfile.TemporaryDirectory() as d,patch.object(ocr,'LOCAL',Path(d)),patch.object(ocr,'_engine',None),patch.dict(os.environ,{'EYES_OFFLINE_DEMO':'1'}),patch.object(ocr,'cache_runtime_root') as prepare:
            with self.assertRaisesRegex(RuntimeError,'오프라인 OCR 모델'):ocr._load_engine()
            prepare.assert_not_called()

    def test_preflight_distinguishes_missing_models_and_missing_examples(self):
        with tempfile.TemporaryDirectory() as d,patch('eyes.demo_runtime.importlib.util.find_spec',return_value=object()):
            root=Path(d);local=root/'.local';report=preflight(root,local)
            self.assertFalse(report['ready']);self.assertEqual(len(report['missing_models']),4);self.assertEqual(report['missing_examples'],['C001','F001','S001'])
            for name in ['PP-OCRv5_mobile_det','korean_PP-OCRv5_mobile_rec']:
                folder=local/'models/paddlex/official_models'/name;folder.mkdir(parents=True)
                for file in ['inference.json','inference.pdiparams']:(folder/file).write_bytes(b'fixture')
            (root/'data/manifests').mkdir(parents=True);(root/'image.png').write_bytes(b'fixture')
            rows=[{'id':id,'split':'development','image_path':'image.png','partial_image_path':'image.png'} for id in ['C001','F001','S001']]
            (root/'data/manifests/catalog.json').write_text(json.dumps(rows))
            self.assertTrue(preflight(root,local)['ready'])

    def test_build_id_changes_with_service_source_but_ignores_private_files(self):
        with tempfile.TemporaryDirectory() as d,patch.object(config,'ROOT',Path(d)):
            root=Path(d);(root/'app.py').write_text('first');runtime.build_fingerprint.cache_clear();first=runtime.build_fingerprint()
            (root/'.local').mkdir();(root/'.local/private').write_text('private');runtime.build_fingerprint.cache_clear();self.assertEqual(runtime.build_fingerprint(),first)
            (root/'app.py').write_text('changed');runtime.build_fingerprint.cache_clear();self.assertNotEqual(runtime.build_fingerprint(),first)
        runtime.build_fingerprint.cache_clear()

    def test_reuse_requires_both_matching_build_and_offline_mode(self):
        for payload,expected in [({'status':'ok','offline_demo':False,'build_id':'same'},False),({'status':'ok','offline_demo':True,'build_id':'old'},False),({'status':'ok','offline_demo':True,'build_id':'same'},True)]:
            with patch('eyes.demo_runtime.urllib.request.urlopen',return_value=io.BytesIO(json.dumps(payload).encode())):self.assertEqual(probe_server(8770,'same'),expected)

    def test_health_exposes_offline_state_without_enabling_external_ai(self):
        with patch.dict(os.environ,{'EYES_OFFLINE_DEMO':'1'}):
            h=TestClient(app.app).get('/api/health').json();self.assertTrue(h['offline_demo']);self.assertFalse(h['external_ai_enabled']);self.assertFalse(h['paid_api_enabled']);self.assertEqual(len(h['build_id']),24)

    def test_launcher_reuses_a_matching_service_and_does_not_stop_processes(self):
        spec=importlib.util.spec_from_file_location('eyes_demo_start',ROOT/'scripts/start_demo.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as d,patch.object(module,'ROOT',Path(d)),patch.object(module,'preflight',return_value={'ready':True}),patch.object(module,'cache_runtime_root'),patch.object(module,'build_fingerprint',return_value='same'),patch.object(module,'probe_server',return_value=True),patch.object(module.subprocess,'Popen') as start,patch.object(module.webbrowser,'open') as browser,patch.object(sys,'argv',['start_demo.py','--no-browser']),patch('sys.stdout',new=io.StringIO()):
            self.assertEqual(module.main(),0);start.assert_not_called();browser.assert_not_called()
            self.assertTrue(json.loads((Path(d)/'experiments/demo_readiness/launch.json').read_text())['reused'])

if __name__=='__main__':unittest.main()
