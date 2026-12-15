import io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes import ocr,shopping,product_db
from eyes.front_latin import early_quantity_eligible
from eyes.front_guidance import capture_guidance
from eyes.personalization import Profile
from eyes.privacy import retention_scope


def row(text,confidence=.99,polygon=None):
    return {'text':text,'confidence':confidence,'id':text,'polygon':polygon or [[10,15],[150,15],[150,35],[10,35]]}


def reading(*lines):return {'lines':list(lines),'cache_hit':True}


def photo():
    image=Image.new('RGB',(500,333),'white');ImageDraw.Draw(image).text((100,130),'EYES quantity',fill='black')
    stream=io.BytesIO();image.save(stream,'PNG');return stream.getvalue()


class FrontRefinementTests(unittest.TestCase):
    def setUp(self):
        self.products=product_db.load_products();self.banana=next(p for p in self.products if p.name=='바나나라떼')

    def test_no_logo_seed_does_not_decode_image_or_load_model(self):
        with patch('eyes.ocr._load_engine',side_effect=AssertionError('no model')):
            self.assertFalse(ocr.read_front_brand_region(b'not-an-image',reading(row('200mL',.8)))['attempted'])

    def test_one_anchored_tile_maps_coordinates_and_guest_writes_nothing(self):
        seed=row('002U',.8,[[203,151],[307,146],[308,175],[204,180]])
        engine=Mock();engine.predict.return_value=[{'rec_texts':['우유','2U'],'rec_scores':[.99,.98],
             'rec_polys':[[[0,40],[100,40],[100,80],[0,80]],[[120,40],[200,40],[200,80],[120,80]]]}]
        with tempfile.TemporaryDirectory() as folder,patch.object(ocr,'LOCAL',Path(folder)),patch('eyes.ocr._load_engine',return_value=engine),retention_scope(False):
            result=ocr.read_front_brand_region(photo(),reading(seed))
            self.assertEqual(engine.predict.call_count,1);self.assertEqual(result['crop_box'],[200,133,500,333])
            self.assertEqual(result['lines'][0]['polygon'],[[200,153],[250,153],[250,173],[200,173]])
            self.assertEqual(list(Path(folder).rglob('*.json')),[])

    def test_known_name_and_single_partial_quantity_can_try_a_small_crop(self):
        self.assertTrue(early_quantity_eligible(reading(row('덴마크'),row('Drinking yoghurt'),row('Peach'),row('310m',.8)),self.products))
        for lines in [(row('310m',.8),),(row('바나나라떼'),row('310m',.8),row('200m',.8)),(row('바나나라떼'),row('200mL'))]:
            self.assertFalse(early_quantity_eligible(reading(*lines),self.products))

    def test_clipped_m_and_complete_ml_only_schedule_when_number_and_unit_agree(self):
        self.assertTrue(early_quantity_eligible(reading(row('바나나라떼'),row('200m',.8),row('200mL',.8)),self.products))
        for other in ['210mL','200g','300m']:
            self.assertFalse(early_quantity_eligible(reading(row('바나나라떼'),row('200m',.8),row(other,.8)),self.products))

    def test_brand_crop_can_finish_identity_without_whole_scan_or_four_tiles(self):
        base=reading(row('바나나라떼'),row('002U',.8),row('200m',.8))
        region=reading(row('우유2U'),row('200ml'));region['attempted']=True
        with patch('eyes.shopping.read_image',return_value=base) as base_reader,patch('eyes.shopping.read_front_brand_region',return_value=region) as brand,patch('eyes.shopping.read_front_image',side_effect=AssertionError('no whole scan')),patch('eyes.shopping.read_front_quantities',side_effect=AssertionError('no reread')):
            result,facts=shopping.analyze(photo(),Profile(allergens=['우유']),allow_generation=False)
        self.assertEqual(facts[0]['catalog_record']['id'],self.banana.id)
        self.assertEqual(base_reader.call_count,1);brand.assert_called_once()

    def test_brand_never_fills_a_missing_quantity_from_the_db(self):
        base=reading(row('바나나라떼'),row('002U',.8))
        region=reading(row('우유2U'));region['attempted']=True
        with patch('eyes.shopping.read_image',return_value=base),patch('eyes.shopping.read_front_brand_region',return_value=region),patch('eyes.shopping.read_front_image',return_value=reading()),patch('eyes.shopping.read_front_quantities',return_value=reading()):
            result,facts=shopping.analyze(photo(),Profile(allergens=['우유']),allow_generation=False)
        self.assertIsNone(facts[0]['catalog_record']);self.assertEqual(result['allergen_results'][0]['decision'],'UNKNOWN')

    def test_extra_label_photo_never_uses_front_shortcut(self):
        with patch('eyes.shopping.read_front_brand_region',side_effect=AssertionError('no front shortcut')),patch('eyes.shopping.read_front_quantities',side_effect=AssertionError('no front shortcut')),patch('eyes.shopping.read_image',return_value=reading(row('원재료명'))),patch('eyes.pipeline.extract_image',side_effect=ValueError('label route')):
            with self.assertRaisesRegex(ValueError,'label route'):
                shopping.analyze(photo(),Profile(),previous=[{'image_id':'other'}],allow_generation=False)

    def test_pending_front_accepts_a_new_front_photo_without_combining_facts(self):
        base=reading(row('바나나라떼'),row('우유2U'),row('200ml'))
        with patch('eyes.shopping.read_image',return_value=base),patch('eyes.pipeline.extract_image',side_effect=AssertionError('no label VLM')):
            result,facts=shopping.analyze(photo(),Profile(allergens=['우유']),previous=[{'image_id':'other','is_capture_request':True}],allow_generation=False)
        self.assertTrue(result['front_retake']);self.assertEqual(len(facts),1)
        self.assertEqual(facts[0]['catalog_record']['id'],self.banana.id)

    def test_pending_front_retake_does_not_reuse_old_quantity(self):
        base=reading(row('바나나라떼'),row('우유2U'))
        old={'image_id':'other','is_capture_request':True,'identity_observation':{'text':'200ml'}}
        with patch('eyes.shopping.read_image',return_value=base),patch('eyes.shopping.read_front_image',return_value=reading()),patch('eyes.shopping.read_front_quantities',return_value=reading()),patch('eyes.pipeline.extract_image',side_effect=AssertionError('no label VLM')):
            result,facts=shopping.analyze(photo(),Profile(allergens=['우유']),previous=[old],allow_generation=False)
        self.assertTrue(result['front_retake']);self.assertEqual(len(facts),1)
        self.assertIsNone(facts[0]['catalog_record']);self.assertEqual(result['allergen_results'][0]['decision'],'UNKNOWN')

    def test_name_known_quantity_missing_gets_specific_voice_direction(self):
        p=next(p for p in self.products if p.name=='서울우유 딸기')
        observed=product_db.identity(reading(row('서울우유'),row('Strawberry')))
        g=capture_guidance(observed,[{'id':p.id}],self.products)
        self.assertEqual(g['missing_fields'],['quantity']);self.assertIn('g·mL',g['region']);self.assertIn('확정하지 않았',g['instruction'])
        self.assertNotIn(p.quantity,g['instruction'])

    def test_fuzzy_candidate_is_never_described_as_an_observed_name(self):
        p=next(p for p in self.products if p.name=='포카칩오리지널')
        g=capture_guidance(product_db.identity(reading(row('포카침'),row('Original'))),[{'id':p.id}],self.products)
        self.assertIn('product_name_or_flavour',g['missing_fields']);self.assertNotIn(p.name,g['instruction'])


if __name__=='__main__':unittest.main()
