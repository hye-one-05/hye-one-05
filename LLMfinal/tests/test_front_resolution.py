import io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes import product_db as db,shopping,front_orientation
from eyes.front_fields import canonical_text
from eyes.front_resolution import annotate
from eyes.narration import capture_copy,refine
from eyes.personalization import Profile
from eyes.privacy import retention_scope


def row(text,score=.99,polygon=None):return {'text':text,'confidence':score,'id':text,'polygon':polygon or [[10,10],[150,10],[150,35],[10,35]]}
def reading(*rows):return {'lines':list(rows),'cache_hit':True}


class FrontResolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products=db.load_products();cls.nacho=next(p for p in cls.products if p.id=='haccp-c29a780154009d2f1abb0375')

    def lookup(self,*rows):return db.lookup(db.identity(reading(*rows)),self.products)

    def test_literal_korean_spelling_and_bilingual_words_reach_the_same_db(self):
        for words in [('도도한나초 치즈맛','92g'),('도도한 나초','Cheese','92g'),('도도한나쵸','치즈맛','92g')]:
            m=self.lookup(*map(row,words));self.assertEqual((m.get('product') or {}).get('id'),self.nacho.id,words)
        self.assertEqual(canonical_text('가나초코라떼'),'가나초코라떼')

    def test_partial_family_is_a_candidate_without_food_claims(self):
        m=self.lookup(row('도도한나초'),row('92'))
        self.assertIsNone(m['product']);self.assertIn(self.nacho.id,[p['id'] for p in m['front_candidates']])
        self.assertEqual(m['resolution'],'candidates')

    def test_generic_nacho_cheese_never_auto_confirms_a_brand(self):
        self.assertIsNone(self.lookup(row('Nacho'),row('Cheese'),row('92g'))['product'])

    def test_missing_wrong_or_conflicting_sizes_and_other_flavours_never_auto_confirm(self):
        for words in [('도도한나초 치즈맛','92'),('도도한나초 치즈맛','80g'),('도도한나초 살사소스맛','92g'),('도도한나초 사워크림 어니언맛','92g'),('도도한나초 치즈맛 제로','92g'),('도도한나초 치즈맛','92g','80g')]:
            self.assertIsNone(self.lookup(*map(row,words))['product'],words)

    def test_unreadable_text_is_not_catalog_absence(self):
        for rows in [[],[row('puae',.58),row('EIKIARIC',.71)]]:
            m=db.lookup(db.identity(reading(*rows)),self.products);self.assertEqual(m['resolution'],'recognition_failed')
            out=capture_copy({'catalog_lookup':m});self.assertNotIn('DB에 일치하는 정보가 없습니다',out['speech']);self.assertIn('앞면',out['requested_region'])

    def test_unregistered_identity_needs_literal_name_and_quantity_proof(self):
        guard=[{'name':'미등록 감자과자 로즈마리맛','normalized_name':'미등록감자과자로즈마리맛','quantity':'80g','eligible_ids':[]}]
        match={'status':'not_found','product':None,'candidates':[],'method':None}
        with patch('eyes.front_resolution.identity_index',return_value=guard):
            good=annotate(db.identity(reading(row(guard[0]['name']),row('80g'))),match,[self.nacho])
            self.assertEqual(good['resolution'],'catalog_not_found')
            out=capture_copy({'catalog_lookup':good});self.assertIn(guard[0]['name'],out['speech']);self.assertIn('현재 상품 DB',out['speech']);self.assertIn('뒷면',out['requested_region'])
            for rows in [[row('로즈마리맛'),row('80g')],[row(guard[0]['name'],.75),row('80g')],[row(guard[0]['name']),row('80g'),row('90g')]]:
                self.assertNotEqual(annotate(db.identity(reading(*rows)),match,[self.nacho])['resolution'],'catalog_not_found')

    def test_nacho_food_claims_only_follow_confirmed_catalog_identity(self):
        m=self.lookup(row('도도한나초 치즈맛'),row('92g'));profile=Profile(allergens=['땅콩','대두','밀'])
        out=refine(db.describe_catalog(m['product'],profile),profile,[{'ocr':{'lines':[]}}])
        decisions={p['allergen']:p['decision'] for p in out['allergen_results']}
        self.assertEqual(decisions,{'땅콩':'UNKNOWN','대두':'CONTAINS','밀':'CONTAINS'})
        self.assertEqual(out['speech'].count('주의해 주세요'),1)
        self.assertLess(out['speech'].index('함유 표시'),out['speech'].index('주의해 주세요'))

    def test_not_declared_and_multiple_missing_fields_share_one_caution(self):
        result={'source_mode':'label','product_name':'시험 상품','allergen_results':[{'allergen':'땅콩','decision':'NOT_DECLARED_IN_READ_LABEL'},{'allergen':'밀','decision':'UNKNOWN'}],
                'avoid_results':[{'ingredient':'카페인','decision':'UNKNOWN'}],'sugar':None,'needs_additional_image':True}
        out=refine(result,Profile(allergens=['땅콩','밀'],sugar_limit_g_per_100g=10),[{'image_id':'test','ocr':{'lines':[]}}])
        self.assertEqual(out['speech'].count('주의해 주세요'),1)
        for text in ['땅콩','밀','카페인','당류']:self.assertIn(text,out['speech'])
        for text in ['안전합니다','성분이 없습니다','알레르기가 없습니다']:self.assertNotIn(text,out['speech'])

    def test_rotation_maps_coordinates_to_original_without_guest_disk_writes(self):
        image=Image.new('RGB',(120,80),'white');buf=io.BytesIO();image.save(buf,'PNG')
        source=reading(row('도도한나초',polygon=[[10,20],[40,20],[40,50],[10,50]]))
        with tempfile.TemporaryDirectory() as folder,retention_scope(False),patch('eyes.front_orientation.ocr.read_image',return_value=source):
            out=front_orientation.read_rotation(buf.getvalue(),90)
            self.assertEqual(out['lines'][0]['polygon'],[[100,10],[100,40],[70,40],[70,10]])
            self.assertEqual(out['lines'][0]['rotation_degrees'],90)
            self.assertEqual(list(Path(folder).rglob('*')),[])

    def test_rotation_runs_for_vertical_unmatched_text_but_skips_named_candidates(self):
        vertical=reading(row('puae',.6,[[10,10],[40,10],[40,130],[10,130]]))
        empty={'status':'not_found','product':None}
        self.assertTrue(front_orientation.should_rotate(vertical,empty))
        self.assertFalse(front_orientation.should_rotate(vertical,{**empty,'front_candidates':[{'id':self.nacho.id}]}))
        self.assertFalse(front_orientation.should_rotate(reading(row('horizontal')),empty))

    def test_camera_asks_to_turn_sideways_text_before_auto_capture(self):
        from eyes import camera_guidance
        image=Image.new('RGB',(500,333),'white');buf=io.BytesIO();image.save(buf,'PNG')
        vertical=reading(row('puae',.6,[[100,60],[130,60],[130,220],[100,220]]))
        with patch('eyes.camera_guidance.read_image',return_value=vertical):answer=camera_guidance.inspect_frame(buf.getvalue())
        self.assertEqual(answer['code'],'rotated_text');self.assertFalse(answer['ready']);self.assertIn('90도',answer['message'])

    def test_sideways_service_recovery_returns_candidate_without_calling_ai(self):
        image=Image.new('RGB',(500,333),'gray');buf=io.BytesIO();image.save(buf,'PNG')
        original=reading(row('puae',.6,[[10,10],[40,10],[40,160],[10,160]]))
        def rotation(data,angle):return {'lines':[row('도도한나초')] if angle==270 else [],'cache_hit':True}
        with patch('eyes.shopping.read_image',return_value=original),patch('eyes.shopping.read_front_image',return_value=reading()),patch('eyes.shopping.read_front_quantities',return_value=reading()),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.front_orientation.read_rotation',side_effect=rotation),patch('eyes.pipeline.extract_image',side_effect=AssertionError('No VLM for identity candidates')):
            out,facts=shopping.analyze(buf.getvalue(),Profile(allergens=['땅콩','대두','밀']),allow_generation=False)
        self.assertEqual(out['source_mode'],'capture_request');self.assertIn(self.nacho.id,[p['id'] for p in out['front_candidates']])
        self.assertTrue(all(p['decision']=='UNKNOWN' for p in out['allergen_results']))


if __name__=='__main__':unittest.main()
