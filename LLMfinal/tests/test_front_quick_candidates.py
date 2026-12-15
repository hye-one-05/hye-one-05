"""Basic OCR candidates can defer refinement without becoming food evidence."""
import io,sys,unittest
from contextlib import ExitStack
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PIL import Image
from eyes import product_db,shopping
from eyes.front_lookup import early_candidate_ready,package_alias_proof
from eyes.personalization import Profile


def reading(*texts):
    return {'cache_hit':True,'engine':'saved-fixture','lines':[
        {'id':str(i),'text':text,'confidence':.99,'polygon':[[0,i*25],[220,i*25],[220,i*25+20],[0,i*25+20]]}
        for i,text in enumerate(texts)]}


def photo():
    stream=io.BytesIO();Image.new('RGB',(240,180),'blue').save(stream,'PNG');return stream.getvalue()


class FrontQuickCandidateTests(unittest.TestCase):
    def setUp(self):
        self.products=product_db.load_products()
        for p in self.products:p.source.retrieved_at=datetime.now(timezone.utc)
        self.p=next(p for p in self.products if p.name=='포카칩오리지널')
        self.aliases=[('haccp-fc4bc9c5b74c5f95a627eaa8',('Kicker','보성녹차')),
                      ('haccp-d164c93e8a43a42d9ff3cbed',('PAPICO','롯데푸드')),
                      ('haccp-a5bdb0da091c598e0b9999dc',('Ghana','ICED CHOCOLATE DRINK'))]

    def analyze_basic(self,base,**kwargs):
        with ExitStack() as stack:
            stack.enter_context(patch('eyes.product_db.load_products',return_value=self.products))
            stack.enter_context(patch('eyes.shopping.read_image',return_value=base))
            stack.enter_context(patch('eyes.shopping.decode_barcodes',return_value=[]))
            for name in ('read_front_image','read_front_quantities','read_front_brand_region'):
                stack.enter_context(patch('eyes.shopping.'+name,side_effect=AssertionError('extra OCR was deferred')))
            stack.enter_context(patch('eyes.pipeline.extract_image',side_effect=AssertionError('no model allowed')))
            return shopping.analyze(photo(),Profile(allergens=['우유','땅콩']),allow_generation=False,front_mode='quick',**kwargs)

    def test_basic_complete_name_defers_all_extra_ocr_without_food_claims(self):
        result,facts=self.analyze_basic(reading(self.p.name))
        self.assertTrue(result['front_scan_deferred']);self.assertEqual(result['front_candidate_stage'],'basic_ocr')
        self.assertIsNone(facts[0]['catalog_record']);self.assertEqual(result['evidence'],[])
        self.assertTrue(all(row['decision']=='UNKNOWN' for row in result['allergen_results']))
        self.assertIn(self.p.id,[c['id'] for c in result['front_candidates']])
        self.assertGreaterEqual(result['first_candidate_seconds'],0)

    def test_basic_exact_automatic_identity_is_preserved(self):
        result,facts=self.analyze_basic(reading(self.p.name,self.p.quantity))
        self.assertEqual(facts[0]['catalog_record']['id'],self.p.id);self.assertFalse(result['front_scan_deferred'])
        self.assertEqual(result['catalog_lookup']['method'],'front_ocr_exact_name_quantity')

    def test_default_full_mode_keeps_whole_package_scan(self):
        with patch('eyes.shopping.read_image',return_value=reading(self.p.name)),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.shopping.read_front_image',return_value=reading()) as whole,patch('eyes.shopping.read_front_quantities',return_value=reading()):
            result,_=shopping.analyze(photo(),Profile(),allow_generation=False)
        whole.assert_called_once();self.assertEqual(result['front_scan_mode'],'full');self.assertFalse(result['front_scan_deferred'])

    def test_quick_mode_keeps_full_recovery_when_basic_has_no_named_candidate(self):
        with patch('eyes.shopping.read_image',return_value=reading('HELLO','SHOP')),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.shopping.read_front_image',return_value=reading(self.p.name,self.p.quantity)) as whole:
            result,facts=shopping.analyze(photo(),Profile(),allow_generation=False,front_mode='quick')
        whole.assert_called_once();self.assertEqual(facts[0]['catalog_record']['id'],self.p.id)
        self.assertFalse(result['front_scan_deferred'])

    def test_low_confidence_partial_fuzzy_and_generic_names_do_not_defer(self):
        for base in [reading('포카침','Original'),reading('바나나라떼','200ml')]:
            observation=product_db.identity(base);match=product_db.lookup(observation,self.products)
            self.assertFalse(early_candidate_ready(observation,match,self.products))
        for change in [{'confidence':.89},{'partial_left':True}]:
            base=reading(self.p.name);base['lines'][0].update(change)
            observation=product_db.identity(base);match=product_db.lookup(observation,self.products)
            self.assertFalse(early_candidate_ready(observation,match,self.products))

    def test_label_image_keeps_label_pipeline(self):
        with patch('eyes.shopping.read_image',return_value=reading('원재료명')),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.pipeline.extract_image',side_effect=ValueError('label pipeline')):
            with self.assertRaisesRegex(ValueError,'label pipeline'):
                shopping.analyze(photo(),Profile(),allow_generation=False,front_mode='quick')

    def test_three_verified_package_spellings_are_confirmation_candidates_only(self):
        for pid,words in self.aliases:
            p=next(p for p in self.products if p.id==pid)
            result,facts=self.analyze_basic(reading(*words,p.quantity))
            self.assertIsNone(facts[0]['catalog_record']);self.assertTrue(result['front_scan_deferred'])
            candidate=next(c for c in result['front_candidates'] if c['id']==pid)
            self.assertEqual(candidate['candidate_method'],'source_bound_package_alias')
            self.assertEqual(result['evidence'],[])

    def test_package_alias_needs_every_complete_high_confidence_token(self):
        for pid,words in self.aliases:
            p=next(p for p in self.products if p.id==pid)
            self.assertFalse(package_alias_proof(p,reading(words[0])['lines']))
            for change in [{'confidence':.89},{'partial_right':True}]:
                base=reading(*words);base['lines'][0].update(change)
                self.assertFalse(package_alias_proof(p,base['lines']))
            base=reading(*words);base['lines'][0]['text']=words[0]+'ish'
            self.assertFalse(package_alias_proof(p,base['lines']))

    def test_package_alias_stays_bound_to_product_id_and_source_version(self):
        pid,words=self.aliases[0];p=next(p for p in self.products if p.id==pid).model_copy(deep=True)
        p.source.sha256='0'*64;self.assertFalse(package_alias_proof(p,reading(*words)['lines']))
        p=next(p for p in self.products if p.id==pid).model_copy(deep=True);p.id='different-product'
        self.assertFalse(package_alias_proof(p,reading(*words)['lines']))

    def test_alias_spelling_does_not_clear_a_conflict_for_automatic_identity(self):
        pid,words=self.aliases[2];p=next(p for p in self.products if p.id==pid)
        # The source spells 초콜렛, while the printed English is CHOCOLATE.
        # Enrollment may offer a candidate but cannot relax the auto guard.
        match=product_db.lookup(product_db.identity(reading(p.name,*words,p.quantity)),self.products)
        self.assertIsNone(match['product']);self.assertIn(pid,[c['id'] for c in match.get('front_candidates',[])])

    def test_extra_flavour_quantity_foreign_and_label_text_block_alias_candidate(self):
        for pid,words in self.aliases:
            for extra in ('딸기맛','strawberry','제로','999g','수출용','원재료명'):
                match=product_db.lookup(product_db.identity(reading(*words,extra)),self.products)
                self.assertIsNone(match['product'],(pid,extra))
                self.assertNotIn(pid,[c['id'] for c in match.get('front_candidates',[])],(pid,extra))

    def test_pending_front_retake_uses_only_current_basic_evidence(self):
        old={'image_id':'old','is_capture_request':True,'identity_observation':{'text':self.p.quantity}}
        result,facts=self.analyze_basic(reading(self.p.name),previous=[old])
        self.assertTrue(result['front_retake']);self.assertEqual(len(facts),1)
        self.assertIsNone(facts[0]['catalog_record']);self.assertNotIn(self.p.quantity,facts[0]['identity_observation']['text'])


if __name__=='__main__':unittest.main()
