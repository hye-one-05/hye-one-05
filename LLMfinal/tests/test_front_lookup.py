import copy,io,json,sys,unittest
import tempfile
from pathlib import Path
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PIL import Image
from fastapi.testclient import TestClient
from eyes import product_db as db,shopping
from eyes.front_lookup import suggest,sizes
from eyes.personalization import Profile
import app as api_app

def ocr(*texts,confidence=.99):return {'engine':'front-test','cache_hit':True,'lines':[{'id':f'L{i}','text':t,'confidence':confidence,'polygon':[[0,i*35],[200,i*35],[200,i*35+30],[0,i*35+30]]} for i,t in enumerate(texts)]}
def picture():
    out=io.BytesIO();Image.new('RGB',(240,180),'blue').save(out,'PNG');return out.getvalue()

class FrontLookupTests(unittest.TestCase):
    def setUp(self):
        admin_folder=tempfile.TemporaryDirectory()
        self.addCleanup(admin_folder.cleanup)
        admin_local=patch('eyes.admin_store.LOCAL',Path(admin_folder.name))
        admin_local.start()
        self.addCleanup(admin_local.stop)
        self.products=db.load_products()
        for p in self.products:p.source.retrieved_at=datetime.now(timezone.utc)
        self.p=next(p for p in self.products if p.name=='포카칩오리지널')

    def lookup(self,*text,confidence=.99):return db.lookup(db.identity(ocr(*text,confidence=confidence)),self.products)

    def test_specific_full_name_and_quantity_match_without_barcode_or_brand(self):
        result=self.lookup('포카칩오리지널','66g');self.assertEqual(result['product']['id'],self.p.id);self.assertEqual(result['method'],'front_ocr_exact_name_quantity')
        result=self.lookup('오리온포카칩어니언맛','66g');self.assertEqual(result['product']['name'],'포카칩어니언맛')

    def test_name_only_needs_explicit_confirmation(self):
        result=self.lookup('포카칩오리지널');self.assertIsNone(result['product']);self.assertIn(self.p.id,[c['id'] for c in result['front_candidates']])

    def test_low_confidence_exact_name_never_auto_matches(self):
        result=self.lookup('포카칩오리지널','66g',confidence=.85);self.assertIsNone(result['product']);self.assertTrue(result['front_candidates'])

    def test_observed_logo_ocr_typo_suggests_family_only(self):
        result=self.lookup('포카침','Original',confidence=.96);self.assertIsNone(result['product']);self.assertIn(self.p.id,[c['id'] for c in result['front_candidates']])

    def test_other_quantity_zero_and_flavour_do_not_connect(self):
        for text in ['포카칩오리지널 99g','포카칩오리지널 제로 66g','포카칩오리지널 마라맛 66g','포카칩오리지널 어니언 66g']:
            result=self.lookup(text);self.assertIsNone(result['product'],text);self.assertNotIn(self.p.id,[c['id'] for c in result.get('front_candidates',[])],text)

    def test_unregistered_longer_name_from_identity_index_blocks_shorter_product(self):
        observation=db.identity(ocr('포카칩오리지널 제로','66g'))
        guard=[{'normalized_name':db.normalized('포카칩오리지널 제로'),'quantity':'66g','eligible_ids':[]}]
        self.assertIsNone(suggest(observation,[self.p],guard=guard))

    def test_same_name_quantity_with_held_source_never_auto_connects(self):
        observation=db.identity(ocr(self.p.name,self.p.quantity))
        guard=[{'normalized_name':db.normalized(self.p.name),'quantity':self.p.quantity,'eligible_ids':[]}]
        result=suggest(observation,[self.p],guard=guard);self.assertIsNone(result['product']);self.assertTrue(result['candidates'])

    def test_collision_and_generic_food_names_require_confirmation(self):
        p=self.p.model_copy(deep=True);p.id='front-name-collision';result=suggest(db.identity(ocr(p.name,p.quantity)),[p,self.p],guard=[]);self.assertIsNone(result['product']);self.assertEqual(len(result['candidates']),2)
        p.name='유기농저지방우유';p.family=p.name;p.aliases=[p.name];p.quantity='200ml'
        result=suggest(db.identity(ocr(p.name,p.quantity)),[p],guard=[]);self.assertIsNone(result['product'])

    def test_foreign_market_and_stale_record_not_supplied(self):
        self.assertIsNone(self.lookup('포카칩오리지널 66g 수출용')['product'])
        mixed=ocr('포카칩오리지널','66g');mixed['lines']+=ocr('수출용',confidence=.8)['lines']
        self.assertIsNone(db.lookup(db.identity(mixed),self.products)['product'])
        mixed['lines'][-1]['text']='99g'
        self.assertIsNone(db.lookup(db.identity(mixed),self.products)['product'])
        self.p.source.retrieved_at=datetime.now(timezone.utc)-timedelta(days=91)
        self.assertEqual(self.lookup('포카칩오리지널','66g')['status'],'stale')

    def test_metric_equivalence_and_marketing_does_not_call_label_pipeline(self):
        self.assertEqual(sizes('0.2L'),sizes('200ml'))
        self.assertFalse(shopping.label_visible(ocr('국산 검은콩 함유','베지밀')))
        self.assertTrue(shopping.label_visible(ocr('원재료명','우유 함유')))

    def test_api_candidate_confirmation_is_bound_to_photo_owner_and_fresh_source(self):
        for name in ['read_front_image','read_front_quantities']:
            mock=patch('eyes.shopping.'+name,return_value={'lines':[],'cache_hit':True});mock.start();self.addCleanup(mock.stop)
        client=TestClient(api_app.app);profile={'allergens':['우유','땅콩']}
        with patch('app.analysis_owner',return_value='front-owner-a'),patch('eyes.product_db.load_products',return_value=self.products),patch('eyes.shopping.read_image',return_value=ocr('포카칩오리지널')),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.pipeline.extract_image',side_effect=AssertionError('No AI allowed')):
            response=client.post('/api/analyze',data={'profile':json.dumps(profile)},files={'image':('front.png',picture(),'image/png')});self.assertEqual(response.status_code,200,response.text)
            pending=response.json();self.assertEqual(pending['source_mode'],'capture_request');self.assertTrue(all(x['decision']=='UNKNOWN' for x in pending['allergen_results']));self.assertEqual(pending['evidence'],[])
            payload={'analysis_id':pending['analysis_id'],'product_id':self.p.id,'profile':profile}
            self.assertEqual(client.post('/api/confirm-product',json=payload|{'product_id':'never-offered'}).status_code,400)
            with patch('app.analysis_owner',return_value='front-owner-b'):self.assertEqual(client.post('/api/confirm-product',json=payload).status_code,404)
            old_hash=self.p.source.sha256;self.p.source.sha256='0'*64
            self.assertEqual(client.post('/api/confirm-product',json=payload).status_code,400);self.p.source.sha256=old_hash
            response=client.post('/api/confirm-product',json=payload);self.assertEqual(response.status_code,200,response.text)
            result=response.json();self.assertEqual(result['source_mode'],'catalog');self.assertEqual(result['catalog_lookup']['method'],'user_confirmed_front_candidate');self.assertTrue(result['needs_additional_image']);self.assertNotIn('front_candidates',result)
            again=client.post('/api/rephrase',json={'analysis_id':result['analysis_id'],'profile':{'allergens':['대두']}});self.assertEqual(again.status_code,200);self.assertEqual(again.json()['allergen_results'][0]['decision'],'CONTAINS');self.assertEqual(again.json()['identity_confirmation'],'user_confirmed_front_candidate');self.assertIn('직접 선택',again.json()['source_scope_note'])

if __name__=='__main__':unittest.main()
