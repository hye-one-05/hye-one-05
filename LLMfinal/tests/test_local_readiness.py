import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as webapp
from eyes.budget import BudgetError
from eyes.credentials import CredentialError
from eyes.gemini import GeminiError
from eyes.imaging import prepare_image
from eyes.personalization import Profile,describe,same_product
from eyes.pipeline import analyze


def png(image):
    out=io.BytesIO();image.save(out,'PNG');return out.getvalue()


def fact(image_id,name,allergens):
    return {'image_id':image_id,'image_meta':{'size':[200,200]},'verified':{
        'image_id':image_id,'values':{'product_name':name},'allergens':allergens,
        'sugar':None,'evidence':[]},'ocr':{'lines':[]},'cache_hit':True,'latency_seconds':0}


class InputAndPolicyTests(unittest.TestCase):
    def test_duplicate_rejected_before_model_call(self):
        data=png(Image.new('RGB',(160,160),'blue'));_,meta=prepare_image(data)
        with patch('eyes.pipeline.extract_image') as extract:
            with self.assertRaisesRegex(ValueError,'이미 확인한 사진'):
                analyze(data,Profile(),[{'image_id':meta['sha256'][:16]}])
            extract.assert_not_called()

    def test_exif_rotation_matches_coordinate_space(self):
        image=Image.new('RGB',(60,30),'red');exif=Image.Exif();exif[274]=6
        out=io.BytesIO();image.save(out,'JPEG',exif=exif)
        data,meta=prepare_image(out.getvalue())
        self.assertEqual(Image.open(io.BytesIO(data)).size,(30,60))
        self.assertEqual(meta['size'],[30,60])

    def test_too_many_pixels_rejected_before_decode(self):
        with self.assertRaisesRegex(ValueError,'2,500만'):
            prepare_image(png(Image.new('RGB',(6000,4500),'white')))

    def test_base_name_and_named_flavour_are_not_the_same_identity(self):
        self.assertFalse(same_product({'values':{'product_name':'상품A'}},{'values':{'product_name':'상품A 초코맛'}}))

    def test_large_mass_is_normalized_but_volume_and_ambiguous_mass_are_not(self):
        for basis in ['1100g당','100ml당','100g과 20g당']:
            verified={'values':{'product_name':'상품A'},'allergens':[],'sugar':{'value_g':4,'basis':basis},'evidence':[]}
            result=describe([verified],Profile(sugar_limit_g_per_100g=10))
            comparison=result['sugar_comparison']
            if basis=='1100g당':
                self.assertAlmostEqual(comparison['value_g_per_100g'],4/11)
                self.assertEqual(comparison['decision'],'WITHIN_LIMIT')
                self.assertIn('환산',result['speech'])
            else:
                self.assertEqual(comparison['decision'],'UNKNOWN')
                self.assertIsNone(comparison['value_g_per_100g'])
                self.assertNotIn('기준 이하',result['speech'])


class RecoveryAndFailureApiTests(unittest.TestCase):
    def setUp(self):
        admin_folder=tempfile.TemporaryDirectory()
        self.addCleanup(admin_folder.cleanup)
        admin_local=patch('eyes.admin_store.LOCAL',Path(admin_folder.name))
        admin_local.start()
        self.addCleanup(admin_local.stop)
        self.client=TestClient(webapp.app)
        self.identifier='test-recovery-'+str(time.time_ns())
        first=fact('first','첫상품',[{'allergen':'우유','kind':'CONTAINS'}])
        second=fact('second','둘째상품',[{'allergen':'땅콩','kind':'CONTAINS'}])
        webapp.remember_session(self.identifier,[first,second],[b'first image',b'second image'])

    def tearDown(self):
        with webapp._session_lock:
            for key in list(webapp._sessions):
                if key==self.identifier or webapp._sessions[key].get('notice'):
                    del webapp._sessions[key]

    def test_explicit_restart_uses_only_selected_image_and_no_model(self):
        profile={'allergens':['우유','땅콩']}
        with patch('eyes.pipeline.extract_image',side_effect=AssertionError('no model call')):
            r=self.client.post('/api/restart-from-image',json={'analysis_id':self.identifier,'image_index':1,'profile':profile})
            self.assertEqual(r.status_code,200)
            data=r.json();self.assertEqual(data['product_name'],'둘째상품')
            self.assertEqual({x['allergen']:x['decision'] for x in data['allergen_results']},{'우유':'UNKNOWN','땅콩':'CONTAINS'})
            self.assertEqual(len(data['images']),1)
            self.assertEqual(self.client.get('/api/images/'+data['analysis_id']+'/0').content,b'second image')
            changed=self.client.post('/api/rephrase',json={'analysis_id':data['analysis_id'],'profile':{'allergens':['우유']}})
            self.assertIn('이전 사진의 정보는 합치지 않았습니다',changed.json()['speech'])
            self.assertEqual(changed.json()['allergen_results'][0]['decision'],'UNKNOWN')

    def test_restart_rejects_invalid_index(self):
        r=self.client.post('/api/restart-from-image',json={'analysis_id':self.identifier,'image_index':2,'profile':{}})
        self.assertEqual(r.status_code,422)

    def test_expired_analysis_is_a_friendly_404(self):
        webapp._sessions[self.identifier]['at']=time.time()-3601
        r=self.client.post('/api/rephrase',json={'analysis_id':self.identifier,'profile':{}})
        self.assertEqual(r.status_code,404)
        self.assertIn('만료',r.json()['detail'])

    def test_empty_analysis_id_is_validated(self):
        self.assertEqual(self.client.post('/api/rephrase',json={'analysis_id':'','profile':{}}).status_code,422)

    def test_model_and_budget_errors_are_visible_and_sanitized(self):
        for error,status,part in [(GeminiError(403,'private provider message'),503,'사용 권한'),
                                  (GeminiError(429,'private provider message'),503,'사용 한도'),
                                  (GeminiError(503,'private provider message'),503,'혼잡'),
                                  (GeminiError(None,'private provider message'),503,'연결'),
                                  (BudgetError('로컬 예산 한도'),429,'예산'),
                                  (CredentialError('secret details'),503,'키 설정')]:
            with patch('app.analyze',side_effect=error):
                r=self.client.post('/api/analyze',files={'image':('a.png',b'test','image/png')},data={'profile':'{}'})
            self.assertEqual(r.status_code,status)
            self.assertIn(part,r.json()['detail']);self.assertNotIn('private provider',r.text);self.assertNotIn('secret details',r.text)

    def test_api_responses_are_not_cached(self):
        self.assertEqual(self.client.get('/api/health').headers['cache-control'],'no-store')

    def test_missing_demo_files_are_not_offered_or_crashed(self):
        row={'id':'D001','split':'development','name':'예시','source_type':'official_page_capture','source_url':'https://example.com',
             'image_path':'missing-raw.png','partial_image_path':'missing-partial.png'}
        with patch('app.catalog',return_value=[row]):
            self.assertEqual([row for row in self.client.get('/api/samples').json() if not row.get('replay_mode')],[])
            self.assertEqual(self.client.get('/api/samples/D001/image').status_code,404)
            r=self.client.post('/api/analyze-sample',json={'sample_id':'D001','profile':{}})
            self.assertEqual(r.status_code,404)


if __name__=='__main__':unittest.main()
