from pathlib import Path
import copy,io,json,sys,tempfile,unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes import product_db as db,shopping
from eyes.personalization import Profile
from eyes.haccp_import import stage_response
from eyes.credentials import load_haccp_api_key,CredentialError


def ocr(text,confidence=.99):return {'lines':[{'text':text,'confidence':confidence,'id':'L1','polygon':[[0,0],[100,0],[100,30],[0,30]]}],'engine':'test','cache_hit':True}


def picture(color='blue'):
    out=io.BytesIO();Image.new('RGB',(220,160),color).save(out,'PNG');return out.getvalue()


def fresh_products():
    records=[x for x in db.load_products() if x.source.kind=='manufacturer']
    for p in records:p.source.retrieved_at=datetime.now(timezone.utc)
    return records


class ProductLookupTests(unittest.TestCase):
    def setUp(self):self.products=fresh_products()

    def lookup(self,text,**kwargs):return db.lookup(db.identity(ocr(text,kwargs.get('confidence',.99)),kwargs.get('barcodes',[])),self.products)

    def test_exact_variant_brand_and_quantity_matches(self):
        result=self.lookup('오리온 꼬북칩 콘스프맛 80g');self.assertEqual(result['status'],'matched');self.assertEqual(result['product']['variant'],'콘스프맛')

    def test_family_only_or_missing_variant_or_quantity_cannot_match(self):
        for text in ['꼬북칩','오리온 꼬북칩 80g','오리온 꼬북칩 콘스프맛']:
            self.assertEqual(self.lookup(text)['status'],'identity_incomplete',text)

    def test_other_size_flavour_product_or_foreign_market_blocked(self):
        for text in ['오리온 꼬북칩 콘스프맛 160g','오리온 꼬북칩 콘스프맛 초코츄러스맛 80g','오리온 뉴룽지 매운맛 75g','오리온 꼬북칩 콘스프맛 80g 수출용','오리온 오징어땅콩 98g 뉴룽지 75g','오리온 뉴룽지 미니 75g']:
            self.assertEqual(self.lookup(text)['status'],'conflict',text)

    def test_low_confidence_or_unknown_returns_no_food_fact(self):
        for result in [self.lookup('오리온 꼬북칩 콘스프맛 80g',confidence=.89),self.lookup('처음보는상품 70g')]:
            self.assertIsNone(result['product']);self.assertEqual(result['status'],'not_found')

    def test_known_alternative_size_does_not_veto_an_exact_size_match(self):
        alternate=self.products[0].model_copy(deep=True);alternate.id='fixture-alternate-size';alternate.quantity='160g';self.products.append(alternate)
        for quantity in ['80g','160g']:
            result=self.lookup('오리온 꼬북칩 콘스프맛 '+quantity);self.assertEqual(result['status'],'matched');self.assertEqual(result['product']['quantity'],quantity)

    def test_live_haccp_record_does_not_bypass_package_version_recheck(self):
        p=next(x for x in db.load_products() if x.id=='haccp-19870415003292-corn-160g-kr');p.source.retrieved_at=datetime.now(timezone.utc)
        result=db.describe_catalog(p.model_dump(mode='json'),Profile(allergens=['우유']))
        self.assertEqual(result['allergen_results'][0]['decision'],'CONTAINS');self.assertTrue(result['needs_additional_image']);self.assertIn('포장 버전',result['speech'])

    def test_gtin_checksum_and_exact_barcode_collision(self):
        self.assertTrue(db.valid_gtin('8801117784508'));self.assertFalse(db.valid_gtin('8801117784509'));self.assertFalse(db.valid_gtin('0000000000000'))

    def test_barcode_matches_and_ocr_conflict_vetoes(self):
        self.products[0].barcodes=['8801117784508']
        self.assertEqual(self.lookup('',barcodes=['8801117784508'])['status'],'matched')
        self.assertEqual(self.lookup('160g',barcodes=['8801117784508'])['status'],'conflict')
        self.products[1].barcodes=['8801117784508'];self.assertEqual(self.lookup('',barcodes=['8801117784508'])['status'],'ambiguous')

    def test_stale_and_future_sources_do_not_supply_facts(self):
        for delta in [timedelta(days=-91),timedelta(days=2)]:
            self.products[0].source.retrieved_at=datetime.now(timezone.utc)+delta
            self.assertEqual(self.lookup('오리온 꼬북칩 콘스프맛 80g')['status'],'stale')

    def test_missing_allergen_is_unknown_not_absent_and_source_is_distinct(self):
        p=self.products[0].model_dump(mode='json');result=db.describe_catalog(p,Profile(allergens=['우유','땅콩'],sugar_limit_g_per_100g=10))
        self.assertEqual({x['allergen']:x['decision'] for x in result['allergen_results']},{'우유':'CONTAINS','땅콩':'UNKNOWN'})
        self.assertIsNone(result['sugar']);self.assertTrue(result['needs_additional_image']);self.assertIn('상품 DB',result['speech'])
        self.assertTrue(all(e['status']=='CATALOG_SUPPORTED' and not e['lines'] for e in result['evidence']))

    def test_negative_declaration_and_bad_source_rejected(self):
        p=self.products[0].model_dump(mode='json')
        for quote in ['우유 미함유','우유 0%','우유 함유하지 않음']:
            with self.assertRaises(ValueError):db.Declaration(allergen='우유',kind='CONTAINS',quote=quote)
        p['source']['url']='javascript:alert(1)'
        with self.assertRaises(ValueError):db.Product.model_validate(p)


class ShoppingRoutingTests(unittest.TestCase):
    def setUp(self):
        self.products=fresh_products()
        for name in ['read_front_image','read_front_quantities']:
            mock=patch('eyes.shopping.'+name,return_value={'lines':[],'cache_hit':True});mock.start();self.addCleanup(mock.stop)

    def analyze(self,text,profile=None):
        with patch('eyes.shopping.read_image',return_value=ocr(text)),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.product_db.load_products',return_value=self.products),patch('eyes.pipeline.extract_image',side_effect=AssertionError('catalog step cannot call VLM')):
            return shopping.analyze(picture(),profile or Profile(allergens=['우유']))

    def test_catalog_hit_and_profile_change_never_call_extraction(self):
        result,facts=self.analyze('오리온 꼬북칩 콘스프맛 80g');self.assertEqual(result['source_mode'],'catalog');self.assertEqual(result['allergen_results'][0]['decision'],'CONTAINS')
        with patch('eyes.pipeline.extract_image',side_effect=AssertionError()):changed=shopping.describe_facts(facts,Profile(allergens=['땅콩']))
        self.assertEqual(changed['allergen_results'][0]['decision'],'UNKNOWN')

    def test_unconfirmed_front_requests_identity_without_claiming_catalog_absence(self):
        result,facts=self.analyze('알수없는 과자 70g');self.assertEqual(result['source_mode'],'capture_request');self.assertIn('앞면',result['requested_region']);self.assertEqual(result['allergen_results'][0]['decision'],'UNKNOWN')
        self.assertEqual(result['identification_status'],'identity_incomplete');self.assertNotIn('DB에 일치하는 정보가 없습니다',result['speech'])

    def test_visible_label_uses_existing_extraction(self):
        normalized,meta=shopping.prepare_image(picture());fact={'image_id':meta['sha256'][:16],'image_meta':meta,'cache_hit':True,'ocr':ocr('원재료 우유'),'verified':{'values':{'product_name':'표시상품'},'allergens':[{'allergen':'우유','kind':'CONTAINS'}],'sugar':None,'evidence':[]}}
        with patch('eyes.shopping.read_image',return_value=ocr('원재료 우유')),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.product_db.load_products',return_value=[]),patch('eyes.pipeline.extract_image',return_value=fact) as extract:
            result,_=shopping.analyze(picture(),Profile(allergens=['우유']))
        extract.assert_called_once();self.assertEqual(result['source_mode'],'label');self.assertEqual(result['allergen_results'][0]['decision'],'CONTAINS')

    def test_unknown_first_then_label_uses_only_second_facts(self):
        _,previous=self.analyze('알수없는 과자 70g');data=picture('green');_,meta=shopping.prepare_image(data)
        extracted={'image_id':meta['sha256'][:16],'image_meta':meta,'cache_hit':True,'ocr':ocr('원재료 우유'),'verified':{'values':{'product_name':'확인상품'},'allergens':[{'allergen':'우유','kind':'CONTAINS'}],'sugar':None,'evidence':[]}}
        with patch('eyes.shopping.read_image',return_value=ocr('원재료 우유')),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.product_db.load_products',return_value=[]),patch('eyes.pipeline.extract_image',return_value=extracted):
            result,facts=shopping.analyze(data,Profile(allergens=['우유']),previous)
        self.assertEqual(len(result['images']),2);self.assertEqual(result['allergen_results'][0]['decision'],'CONTAINS');self.assertIn('합치지',result['source_scope_note'])
        with self.assertRaises(ValueError):shopping.analyze(picture('red'),Profile(),facts)

    def test_unlinked_additional_photo_does_not_merge_catalog_facts(self):
        _,previous=self.analyze('오리온 꼬북칩 콘스프맛 80g');data=picture('red');_,meta=shopping.prepare_image(data)
        extracted={'image_id':meta['sha256'][:16],'image_meta':meta,'cache_hit':True,'ocr':ocr('원재료'),'verified':{'values':{'product_name':'다른상품'},'allergens':[],'sugar':None,'evidence':[]}}
        with patch('eyes.shopping.read_image',return_value=ocr('원재료')),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.product_db.load_products',return_value=[]),patch('eyes.pipeline.extract_image',return_value=extracted):result,_=shopping.analyze(data,Profile(allergens=['우유']),previous)
        self.assertTrue(result['merge_blocked']);self.assertEqual(result['allergen_results'][0]['decision'],'UNKNOWN')

    def test_linked_but_conflicting_allergy_sources_abstain_and_keep_both_sources(self):
        _,previous=self.analyze('오리온 꼬북칩 콘스프맛 80g');data=picture('red');_,meta=shopping.prepare_image(data)
        extracted={'image_id':meta['sha256'][:16],'image_meta':meta,'cache_hit':True,'ocr':ocr('원재료'),'verified':{'image_id':meta['sha256'][:16],'values':{'product_name':'꼬북칩 콘스프맛'},'allergens':[{'allergen':'우유','kind':'MAY_CONTAIN'}],'sugar':None,'evidence':[]}}
        with patch('eyes.shopping.read_image',return_value=ocr('오리온 꼬북칩 콘스프맛 80g 원재료')),patch('eyes.shopping.decode_barcodes',return_value=[]),patch('eyes.product_db.load_products',return_value=self.products),patch('eyes.pipeline.extract_image',return_value=extracted):result,_=shopping.analyze(data,Profile(allergens=['우유']),previous)
        self.assertEqual(result['allergen_results'][0]['decision'],'UNKNOWN');self.assertTrue(result['source_conflict']);self.assertIn('함유 표시가 있었습니다',result['speech']);self.assertIn('previous_catalog',result)

    def test_duplicate_is_rejected_before_local_ocr_or_vlm(self):
        _,previous=self.analyze('오리온 꼬북칩 콘스프맛 80g')
        with patch('eyes.shopping.read_image') as local,patch('eyes.pipeline.extract_image') as extract:
            with self.assertRaises(ValueError):shopping.analyze(picture(),Profile(),previous)
        local.assert_not_called();extract.assert_not_called()


class HaccpStagingTests(unittest.TestCase):
    def test_actual_ok_header_is_accepted(self):
        staged=stage_response({'header':{'resultCode':'OK','resultMessage':'success'},'body':{'items':[{'item':{'prdlstReportNo':'fixture','prdlstNm':'시험제품','capacity':'80g'}}]}})
        self.assertEqual(len(staged),1);self.assertFalse(staged[0]['reviewed'])
    def test_missing_fields_and_empty_allergy_stay_missing_and_unreviewed(self):
        data={'response':{'header':{'resultCode':'00'},'body':{'items':{'item':{'prdlstReportNo':'test-1','prdlstNm':'시험상품','allergy':'','rawmtrl':None,'barcode':'bad','capacity':'80g'}}}}}
        row=stage_response(data)[0];self.assertIsNone(row['allergy_text']);self.assertIsNone(row['ingredients_text']);self.assertFalse(row['reviewed']);self.assertIn('allergy',row['missing_fields']);self.assertEqual(row['barcodes'],[])

    def test_failed_response_is_not_an_empty_success(self):
        with self.assertRaises(ValueError):stage_response({'response':{'header':{'resultCode':'30','resultMsg':'private key must not be echoed'}}})
        with self.assertRaises(ValueError):stage_response({'body':{'items':[{'prdlstNm':'이름만있음'}]}})

    def test_haccp_credential_is_separate_and_uses_its_own_entropy(self):
        import os,base64
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);folder=root/'.local/credentials';folder.mkdir(parents=True)
            (folder/'haccp.dpapi.json').write_text(json.dumps({'version':1,'protection':'windows-dpapi-current-user','ciphertext':base64.b64encode(b'fixture').decode()}),encoding='utf-8')
            with patch.dict(os.environ,{'HACCP_API_KEY':''}),patch('eyes.credentials._unprotect_current_user',return_value=b'haccp-fixture-key') as decrypt:
                self.assertEqual(load_haccp_api_key(root),'haccp-fixture-key');self.assertEqual(decrypt.call_args.args[1],b'EYES:HACCP_API_KEY:v1')
            self.assertFalse((folder/'gemini.dpapi.json').exists())


if __name__=='__main__':unittest.main()
