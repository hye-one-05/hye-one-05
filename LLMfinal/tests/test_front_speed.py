"""Identity/uncertainty regressions for adaptive CPU front processing."""
import io,json,hashlib,re,tempfile
import sys
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image,ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes import ocr,shopping,product_db
from eyes.front_latin import supported_quantity_rows
from eyes.front_latin import _compatible_quantity_cache
from eyes.personalization import Profile
from eyes.privacy import retention_scope


def photo(textured=False):
    image=Image.new('RGB',(320,240),'#808080')
    if textured:ImageDraw.Draw(image).rectangle((80,80,140,100),fill='white')
    stream=io.BytesIO();image.save(stream,format='PNG');return stream.getvalue()


def reading(*values):
    return {'engine':'fixture','cache_hit':True,'lines':[
        {'id':str(i),'text':v,'confidence':.99,'polygon':[[5,i*25],[210,i*25],[210,i*25+20],[5,i*25+20]]}
        for i,v in enumerate(values)]}


class FrontSpeedTests(unittest.TestCase):
    def legacy_fixture(self,folder,data,source='750m',contradiction=False):
        base=reading('Denmark','Buttermilk',source)['lines']
        objects=[x|{'pass_id':'front_whole_object'} for x in base]
        detail=reading('200ml')['lines'] if contradiction else []
        cache=Path(folder)/'cache/ocr';cache.mkdir(parents=True,exist_ok=True)
        for suffix,lines in [('',base),('/detail-grid2-scale2-v1',detail)]:
            key=hashlib.sha256(data+(ocr.OCR_VERSION+suffix).encode()).hexdigest()
            (cache/(key+'.json')).write_text(json.dumps({'lines':lines}),encoding='utf-8')
        selected=sorted([x for x in base+detail+objects if re.search(r'[0-9]+\s*(?:ml|m|mg|kg|g|l)\b',x['text'],re.I)],key=lambda x:-x['confidence'])[:12]
        key=hashlib.sha256(data+json.dumps(selected,ensure_ascii=False,sort_keys=True).encode()+b'/front-english-quantity-v1').hexdigest()
        token={'recognized_line':'750ml','confidence':.99,'polygon':base[-1]['polygon'],
               'numeric_support':{'quote':source,'line_id':base[-1]['id']}}
        (cache/(key+'.json')).write_text(json.dumps({'lines':[token]}),encoding='utf-8')
        return {'front_object_pass':{'crop_box':[0,0,320,240]},'lines':base+objects}

    def test_legacy_cache_requires_the_same_photo_and_literal_source(self):
        data=photo(True)
        with tempfile.TemporaryDirectory() as folder,patch('eyes.front_latin.LOCAL',Path(folder)):
            source=self.legacy_fixture(folder,data)
            result=_compatible_quantity_cache(data,source)
            self.assertTrue(result['cache_hit']);self.assertTrue(result['legacy_cache_validated'])
            self.assertEqual(result['recognition_windows'],0)
            self.assertEqual(result['lines'][0]['text'],'750ml')
            self.assertIsNone(_compatible_quantity_cache(data+b'different-photo',source))

    def test_legacy_cache_does_not_resurrect_a_changed_unit(self):
        data=photo(True)
        with tempfile.TemporaryDirectory() as folder,patch('eyes.front_latin.LOCAL',Path(folder)):
            source=self.legacy_fixture(folder,data,source='750g')
            self.assertIsNone(_compatible_quantity_cache(data,source))

    def test_legacy_cache_cannot_erase_a_contradictory_tile(self):
        data=photo(True)
        with tempfile.TemporaryDirectory() as folder,patch('eyes.front_latin.LOCAL',Path(folder)):
            source=self.legacy_fixture(folder,data,contradiction=True)
            self.assertIsNone(_compatible_quantity_cache(data,source))

    def test_blank_abstains_without_loading_any_ocr_model(self):
        with patch('eyes.ocr._load_engine',side_effect=AssertionError('no model')):
            result,facts=shopping.analyze(photo(),Profile(allergens=['우유','땅콩']),allow_generation=False)
        self.assertEqual(result['capture_quality'],'constant_frame')
        self.assertEqual(result['source_mode'],'capture_request')
        self.assertTrue(result['needs_additional_image'])
        self.assertTrue(all(x['decision']=='UNKNOWN' for x in result['allergen_results']))
        self.assertIn('카메라 덮개',result['speech'])

    def test_small_text_on_flat_background_is_not_discarded(self):
        engine=MagicMock();engine.predict.return_value=[]
        with patch('eyes.ocr._load_engine',return_value=engine),retention_scope(False):
            result=ocr.read_image(photo(True),cache=False)
        engine.predict.assert_called_once()
        self.assertFalse(result.get('empty_image',False))

    def test_quantity_unit_cannot_be_changed_by_recognizer(self):
        line=reading('내용량 200g')['lines'][0]
        values=[{'text':'200ml','confidence':.99,'polygon':line['polygon']}]
        self.assertEqual(supported_quantity_rows(values,line),[])
        values[0]['text']='200g';self.assertTrue(supported_quantity_rows(values,line))

    def test_crop_cannot_replace_an_incomplete_number(self):
        line=reading('310m')['lines'][0]
        for token in ['10ml','315ml','310g']:
            self.assertEqual(supported_quantity_rows([{'text':token,'confidence':.99,'polygon':line['polygon']}],line),[])

    def test_literal_bilingual_product_and_quantity_are_required(self):
        products=product_db.load_products()
        product=next(p for p in products if p.name=='덴마크 버터우유')
        result=product_db.lookup(product_db.identity(reading('Denmark','Buttermilk',product.quantity)),products)
        self.assertEqual(result['product']['id'],product.id)
        for text in [('Denmark','Buttermilk'),('Denmarkshire','Buttermilk',product.quantity),('Denmark','Buttermilk','199ml')]:
            self.assertIsNone(product_db.lookup(product_db.identity(reading(*text)),products)['product'])

    def test_generic_product_name_and_known_quantity_still_need_confirmation(self):
        result=product_db.lookup(product_db.identity(reading('바나나라떼','200ml')))
        self.assertIsNone(result['product'])
        self.assertTrue(result.get('front_candidates'))

    def test_no_candidate_uses_detail_recovery_without_a_vlm(self):
        products=product_db.load_products()
        p=next(x for x in products if x.name=='포카칩오리지널')
        simple=reading('HELLO','SHOP')
        detail=reading(p.name,p.quantity)
        with patch('eyes.shopping.read_image',side_effect=lambda data,detailed=False: detail if detailed else simple) as reads,patch('eyes.shopping.read_front_image',return_value=simple),patch('eyes.shopping.read_front_quantities',return_value={'lines':[],'cache_hit':True}),patch('eyes.pipeline.extract_image',side_effect=AssertionError('no VLM')):
            result,facts=shopping.analyze(photo(True),Profile(allergens=['우유']),allow_generation=False)
        self.assertEqual(result['source_mode'],'catalog')
        self.assertEqual(facts[0]['catalog_record']['id'],p.id)
        self.assertTrue(any(call.kwargs.get('detailed') for call in reads.call_args_list))

    def test_preliminary_lookup_never_promotes_fuzzy_name(self):
        data=product_db.identity(reading('포카침','Original','66g'))
        self.assertIsNone(product_db.lookup(data,precise_only=True)['product'])
        self.assertIsNone(product_db.lookup(data)['product'])
        self.assertTrue(product_db.lookup(data).get('front_candidates'))



if __name__=='__main__':unittest.main()
