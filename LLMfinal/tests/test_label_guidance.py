import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes import shopping, camera_guidance
from eyes.personalization import Profile
from eyes.narration import refine


def picture(color='white',size=(640,480)):
    out=io.BytesIO();Image.new('RGB',size,color).save(out,format='PNG');return out.getvalue()


def line(text,y=60,x=80,width=400,height=24,confidence=.99):
    return {'id':str(y),'text':text,'confidence':confidence,'polygon':[[x,y],[x+width,y],[x+width,y+height],[x,y+height]]}


class LabelNarrationTests(unittest.TestCase):
    def result(self):
        return {'source_mode':'label','allergen_results':[{'allergen':'우유','decision':'CONTAINS'},
            {'allergen':'땅콩','decision':'CONTAINS'},{'allergen':'복숭아','decision':'UNKNOWN'}],
            'avoid_results':[{'ingredient':'팜유','decision':'FOUND'},{'ingredient':'수크랄로스','decision':'UNKNOWN'}],
            'sugar':None,'product_name':None,'needs_additional_image':True,'requested_region':'원재료·알레르기 표시'}

    def fact(self):
        return {'image_id':'label','ocr':{'lines':[line('우유, 땅콩 함유')]}}

    def test_relevant_allergens_grouped_unknown_not_safe(self):
        result=refine(self.result(),Profile(sugar_limit_g_per_100g=10),[self.fact()])
        self.assertIn('우유, 땅콩의 함유 표시',result['speech'])
        self.assertEqual(result['speech'].count('함유 표시가 있습니다'),1)
        self.assertIn('복숭아 관련 정보',result['speech'])
        self.assertEqual(result['speech'].count('주의해 주세요'),1)
        self.assertIn('당류 수치와 기준량',result['speech'])
        self.assertNotIn('안전합니다',result['speech'])
        self.assertIsNone(result['sugar'])

    def test_conflict_speech_uses_final_abstention_not_stale_positive(self):
        result=self.result();result['allergen_results']=[{'allergen':'우유','decision':'UNKNOWN','source_conflict':True}]
        result['previous_catalog']={'allergen_results':[{'allergen':'우유','decision':'CONTAINS'}]}
        result=refine(result,Profile(),[self.fact()])
        self.assertIn('DB와 이번 사진의 표시가 다릅니다',result['speech']);self.assertIn('이전 상품 DB에는 우유 함유 표시가 있었습니다',result['speech'])
        self.assertEqual(result['speech'].count('주의해 주세요'),1)
        self.assertNotIn('함유 표시를 확인했습니다',result['speech'])

    def test_raw_ocr_does_not_change_food_decisions(self):
        result=self.result();result['allergen_results']=[{'allergen':'우유','decision':'UNKNOWN'}]
        result=refine(result,Profile(),[self.fact()])
        self.assertEqual(result['allergen_results'][0]['decision'],'UNKNOWN')
        self.assertEqual(result['label_check']['ocr_lines'][0]['text'],'우유, 땅콩 함유')

    def test_catalog_source_spoken_for_preferences_and_sugar_without_allergies(self):
        result=self.result();result.update(source_mode='catalog',allergen_results=[],sugar={'basis':'100g당','value_g':8})
        result=refine(result,Profile(avoid_ingredients=['팜유'],sugar_limit_g_per_100g=10),[self.fact()])
        self.assertTrue(result['speech'].startswith('상품 DB 기준'))
        self.assertIn('기피 성분 팜유',result['speech'])
        self.assertIn('당류는 100g당 8그램',result['speech'])
        self.assertNotIn('label_check',result)

    def test_unlinked_photo_still_delivers_only_current_photo_warning(self):
        from test_product_db import ShoppingRoutingTests
        helper=ShoppingRoutingTests();helper.setUp()
        try:
            _,previous=helper.analyze('오리온 꼬북칩 콘스프맛 80g')
            data=picture('red');_,meta=shopping.prepare_image(data)
            current={'image_id':meta['sha256'][:16],'image_meta':meta,'cache_hit':True,'ocr':{'lines':[line('땅콩 함유')]},
                'verified':{'image_id':meta['sha256'][:16],'values':{},'allergens':[{'allergen':'땅콩','kind':'CONTAINS'}],'sugar':None,'evidence':[]}}
            with patch('eyes.shopping.read_image',return_value={'engine':'test','lines':[line('땅콩 함유')]}),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.product_db.load_products',return_value=[]),patch('eyes.pipeline.extract_image',return_value=current):
                result,_=shopping.analyze(data,Profile(allergens=['우유','땅콩']),previous)
            self.assertTrue(result['label_only']);self.assertTrue(result['merge_blocked'])
            self.assertEqual({x['allergen']:x['decision'] for x in result['allergen_results']},{'우유':'UNKNOWN','땅콩':'CONTAINS'})
            self.assertEqual(result['source_mode'],'label');self.assertNotIn('previous_catalog',result)
            self.assertIn('정보를 합치지 않고',result['speech'])
        finally:helper.doCleanups()

    def test_unreadable_extra_does_not_call_vlm_or_consume_photo_slot(self):
        from test_product_db import ShoppingRoutingTests
        helper=ShoppingRoutingTests();helper.setUp()
        try:
            _,previous=helper.analyze('오리온 꼬북칩 콘스프맛 80g')
            with patch('eyes.shopping.read_image',return_value={'engine':'test','lines':[]}),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.pipeline.extract_image') as extract:
                with self.assertRaisesRegex(ValueError,'기존 결과는 유지'):shopping.analyze(picture('gray'),Profile(),previous)
            extract.assert_not_called();self.assertEqual(len(previous),1)
        finally:helper.doCleanups()


class CameraGuidanceTests(unittest.TestCase):
    def setUp(self):
        admin_folder=tempfile.TemporaryDirectory()
        self.addCleanup(admin_folder.cleanup)
        admin_local=patch('eyes.admin_store.LOCAL',Path(admin_folder.name))
        admin_local.start()
        self.addCleanup(admin_local.stop)

    def check(self,lines,additional=False):
        with patch('eyes.camera_guidance.read_image',return_value={'lines':lines}) as read:
            result=camera_guidance.inspect_frame(picture(),additional)
        self.assertFalse(read.call_args.kwargs['cache']);return result

    def test_no_text_requests_orientation_and_distance(self):
        result=self.check([]);self.assertEqual(result['code'],'no_text');self.assertFalse(result['ready'])

    def test_front_on_additional_requests_actual_label(self):
        result=self.check([line('시험 과자'),line('80g',y=100)],True)
        self.assertEqual(result['code'],'need_label');self.assertIn('뒷면',result['message'])

    def test_label_can_be_ready_without_food_claim(self):
        result=self.check([line('원재료명'),line('우유, 밀 함유',y=100)],True)
        self.assertTrue(result['ready']);self.assertNotIn('allergen_results',result)

    def test_edge_direction_and_small_type_are_specific(self):
        self.assertEqual(self.check([line('원재료명',x=0),line('우유 함유',y=100)])['code'],'text_edge')
        edge=self.check([line('원재료명',x=0)])
        self.assertEqual(edge['clipped_edges'],['left'])
        self.assertIn('화면 오른쪽',edge['message'])
        self.assertEqual(self.check([line('원재료명',height=8),line('우유 함유',y=100,height=8)])['code'],'small_text')

    def test_low_confidence_never_allows_automatic_capture(self):
        result=self.check([line('원재료명',confidence=.6),line('우유 함유',y=100,confidence=.6)],True)
        self.assertFalse(result['ready'])

    def test_oversized_frame_rejected_before_ocr(self):
        with patch('eyes.camera_guidance.read_image') as read:
            with self.assertRaises(ValueError):camera_guidance.inspect_frame(picture(size=(2000,2000)))
        read.assert_not_called()

    def test_endpoint_bounds_rate_and_has_no_cloud_path(self):
        import app
        from fastapi.testclient import TestClient
        client=TestClient(app.app)
        with patch.object(app,'_camera_checked_at',0),patch('eyes.public_demo.ocr_status',return_value={'ready':True}),patch('eyes.camera_guidance.inspect_frame',return_value={'code':'text_ready','ready':True}) as inspect,patch('eyes.pipeline.extract_image',side_effect=AssertionError('no VLM')):
            self.assertEqual(client.post('/api/camera-check',files={'image':('frame.png',picture())}).json()['code'],'text_ready')
            self.assertEqual(client.post('/api/camera-check',files={'image':('frame.png',picture())}).json()['code'],'waiting')
            inspect.assert_called_once()
        self.assertEqual(client.post('/api/camera-check',files={'image':('frame.png',b'x'*750001)}).status_code,413)
        self.assertEqual(client.post('/api/camera-check',files={'image':('frame.png',picture())},headers={'Origin':'https://other.example'}).status_code,403)

    def test_transient_ocr_does_not_create_frame_cache(self):
        import tempfile
        from eyes import ocr
        class Engine:
            def predict(self,pixels):return [{'rec_texts':[],'rec_scores':[],'rec_polys':[]}]
        with tempfile.TemporaryDirectory() as directory,patch.object(ocr,'LOCAL',Path(directory)),patch.object(ocr,'_load_engine',return_value=Engine()):
            ocr.read_image(picture(),cache=False)
            self.assertEqual(list(Path(directory).rglob('*')),[])

    def test_replace_last_photo_keeps_first_and_checks_ownership(self):
        import app
        first={'image_id':'first'};old={'image_id':'old'}
        session={'facts':[first,old],'images':[b'first',b'old']}
        with patch.object(app,'retrieve_session',return_value=session) as retrieve,patch.object(app,'analyze',return_value=({'analysis_id':'replacement'},[first,{'image_id':'new'}])) as analyze,patch.object(app,'remember_session') as remember,patch.object(app,'summary',return_value={}):
            app.run_analysis(picture(),Profile(),'old-session','owner',True)
        retrieve.assert_called_once_with('old-session','owner')
        self.assertEqual(analyze.call_args.args[2],[first])
        self.assertEqual(remember.call_args.args[2][0],b'first')
        self.assertNotIn(b'old',remember.call_args.args[2])
        self.assertEqual(len(session['facts']),2)


if __name__=='__main__':unittest.main()
