import io,sys,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PIL import Image,ImageDraw,ImageEnhance
from eyes import product_db as db,shopping,ocr as ocr_module
from eyes.front_latin import supported_quantity_rows,read_front_quantities
from eyes.front_fields import name_components
from eyes.personalization import Profile

def line(text,confidence=.99,id='T1'):
    return {'text':text,'confidence':confidence,'id':id,'polygon':[[0,0],[160,0],[160,20],[0,20]]}
def picture():
    output=io.BytesIO();image=Image.new('RGB',(240,180),'white');ImageDraw.Draw(image).rectangle((70,20,170,160),fill='black');image.save(output,'PNG');return output.getvalue()

class FrontAutoV2Tests(unittest.TestCase):
    def setUp(self):
        self.products=db.load_products()
        for p in self.products:p.source.retrieved_at=datetime.now(timezone.utc)
        self.product=next(p for p in self.products if p.name=='덴마크 드링킹 요구르트 복숭아')
    def readings(self,flavour='Peach',quantity='310ml'):
        return {'engine':'v2-test','cache_hit':True,'lines':[line('Drinking yoghurt',id='B'),line('덴마크',id='A'),line(flavour,id='C'),line(quantity,id='D')]}

    def test_bilingual_split_name_and_literal_quantity_auto_connect(self):
        result=db.lookup(db.identity(self.readings()),self.products)
        self.assertEqual(result['product']['id'],self.product.id);self.assertEqual(result['method'],'front_ocr_components_quantity')
        evidence=result['identity_evidence']['name_components'];self.assertTrue(any(x['quote']=='Peach' for x in evidence));self.assertTrue(any(x['quote']=='Drinking yoghurt' for x in evidence))

    def test_fuzzy_korean_spelling_without_literal_flavour_is_not_promoted(self):
        readings=self.readings();readings['lines'][2]=line('복승아')
        self.assertIsNone(db.lookup(db.identity(readings),self.products)['product'])

    def test_other_english_flavour_and_other_quantity_block_automatic_identity(self):
        for flavour,quantity in [('Strawberry','310ml'),('Peach','200ml'),('Peach Strawberry','310ml'),('Peach','310m')]:
            self.assertIsNone(db.lookup(db.identity(self.readings(flavour,quantity)),self.products)['product'],(flavour,quantity))

    def test_low_confidence_name_component_still_needs_confirmation(self):
        readings=self.readings();readings['lines'][2]['confidence']=.85
        self.assertEqual(name_components(self.product,readings['lines']),[]);self.assertIsNone(db.lookup(db.identity(readings),self.products)['product'])

    def test_english_brand_is_not_a_substring_of_unrelated_words(self):
        from types import SimpleNamespace
        p=SimpleNamespace(name='You us 망고우유')
        self.assertEqual(name_components(p,[line('ForYou plus'),line('망고우유')]),[])
        self.assertTrue(name_components(p,[line('YOUUS'),line('망고우유')]))

    def test_english_quantity_is_literal_and_number_must_agree(self):
        source=line('농후발효유/310m',.86)
        predictions=[{'text':'/310ml','confidence':.9322,'polygon':source['polygon']}]
        rows=supported_quantity_rows(predictions,source)
        self.assertEqual(rows[0]['text'],'310ml');self.assertEqual(rows[0]['confidence'],.9322);self.assertEqual(rows[0]['numeric_support']['quote'],source['text']);self.assertTrue(rows[0]['identity_only'])
        for text in ['/10ml','315ml','0ml','310m']:
            self.assertEqual(supported_quantity_rows([predictions[0]|{'text':text}],source),[],text)
        self.assertEqual(supported_quantity_rows([predictions[0]|{'confidence':.89}],source),[])

    def test_no_unit_is_invented_from_database_or_from_bare_number(self):
        self.assertEqual(supported_quantity_rows([{'text':'310','confidence':.999,'polygon':[]}],line('310m',.9)),[])
        readings=self.readings(quantity='310');self.assertIsNone(db.lookup(db.identity(readings),self.products)['product'])

    def test_missing_optional_model_is_offline_fallback(self):
        with patch('eyes.front_latin.available',return_value=False),patch('eyes.front_latin._load') as loader:
            result=read_front_quantities(b'not-an-image',{'lines':[]})
        loader.assert_not_called();self.assertFalse(result['available']);self.assertEqual(result['lines'],[])

    def test_whole_package_crop_preserves_original_coordinate_bounds(self):
        engine=MagicMock();engine.predict.return_value=[{'rec_texts':['310ml'],'rec_scores':[.95],'rec_polys':[[[1,2],[40,2],[40,18],[1,18]]]}]
        import tempfile
        with tempfile.TemporaryDirectory() as directory,patch('eyes.ocr.LOCAL',Path(directory)),patch('eyes.ocr._load_engine',return_value=engine):
            result=ocr_module.read_front_image(picture())
            dark=ImageEnhance.Brightness(Image.open(io.BytesIO(picture()))).enhance(.85);buffer=io.BytesIO();dark.save(buffer,'PNG')
            dim=ocr_module.read_front_image(buffer.getvalue())
            self.assertEqual(result['crop_box'],dim['crop_box'])
        self.assertGreater(result['crop_box'][0],0);self.assertEqual(result['coordinate_space'],'normalized_input_pixels');self.assertTrue(all(0<=x<=240 and 0<=y<=180 for x,y in result['lines'][0]['polygon']))

    def test_new_auto_identity_keeps_database_allergen_evidence_separate(self):
        with patch('eyes.shopping.read_image',return_value=self.readings()),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.product_db.load_products',return_value=self.products),patch('eyes.pipeline.extract_image',side_effect=AssertionError('AI forbidden')):
            result,facts=shopping.analyze(picture(),Profile(allergens=['우유','땅콩']))
        self.assertEqual(result['source_mode'],'catalog');self.assertTrue(result['needs_additional_image']);self.assertEqual({r['allergen']:r['decision'] for r in result['allergen_results']},{'우유':'CONTAINS','땅콩':'UNKNOWN'});self.assertTrue(all(e['status']=='CATALOG_SUPPORTED' and not e['lines'] for e in result['evidence']))

    def test_producer_logo_does_not_displace_recognized_family_candidates(self):
        readings={'lines':[line('고북칩',.75),line('오리온',.99)]}
        result=db.lookup(db.identity(readings),self.products)
        self.assertIsNone(result['product']);self.assertIn('haccp-19870415003292-corn-160g-kr',[x['id'] for x in result.get('front_candidates',[])])

if __name__=='__main__':unittest.main()
