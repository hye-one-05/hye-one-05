import copy,hashlib,json,sys,unittest
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from eyes.catalog_allergy import parse_declarations
from eyes.haccp_catalog import build_catalog,screen,single_quantity,group
from eyes.haccp_import import stage_response
from eyes import product_db as db
from eyes.personalization import Profile

def fixture(**changes):
    raw={'prdlstReportNo':'fixture001','prdlstNm':'시험 초코우유','manufacture':'시험제조사','prdkind':'가공유','capacity':'200ml','barcode':'8801117784508','rawmtrl':'원유 90%, 코코아분말 1%, 설탕','allergy':'우유 함유'}|changes
    return stage_response({'body':{'items':[{'item':raw}]}})[0]

class HaccpCatalogTests(unittest.TestCase):
    def test_exact_list_aliases_and_longest_matching(self):
        declarations,error=parse_declarations('대두,메밀,계란 함유')
        self.assertIsNone(error);self.assertEqual({d['allergen'] for d in declarations},{'대두','메밀','달걀'})
        with self.assertRaises(ValueError):db.Declaration(allergen='밀',kind='CONTAINS',quote='메밀 함유')
        self.assertEqual(db.Declaration(allergen='달걀',kind='CONTAINS',quote='난류 함유').allergen,'달걀')

    def test_unclear_negative_and_mixed_precaution_are_held(self):
        for text in ['없음','알수없음','우유 없음','우유 0%','우유 함유, 땅콩과 같은 제조시설','우유 함유 가능','아황산류 함유','유유,대두','우유(미함유)']:
            self.assertTrue(parse_declarations(text)[1],text)
            products,audit=build_catalog([fixture(allergy=text)]);self.assertEqual(products,[],text)

    def test_shellfish_qualifier_preserved_as_original_quote(self):
        text='우유,조개류(전복,홍합,굴포함) 함유';declarations,error=parse_declarations(text)
        self.assertIsNone(error);self.assertEqual({d['allergen'] for d in declarations},{'우유','조개류'});self.assertTrue(all(d['quote']==text for d in declarations))

    def test_capacity_is_not_guessed_from_multi_size_or_pack(self):
        self.assertEqual(single_quantity('60g(285kcal)'),'60g');self.assertEqual(single_quantity('1.5L'),'1.5l')
        for value in ['125ml*3','200ml/1000ml','40g X 4개입 (160g)','100','0ml','알수없음','100g,200g']:
            self.assertIsNone(single_quantity(value),value)

    def test_soy_oil_cream_and_spoon_yogurt_not_classed_as_drinks(self):
        for value in ['콩기름(대두유)','가공유크림','크림발효유','서류가공품']:self.assertIsNone(group(value),value)
        self.assertIn('non_liquid_or_unclear_drink_package',screen(fixture(prdkind='농후발효유',capacity='83g'))[0])
        self.assertEqual(group('과·채주스'),'beverage')

    def test_gtin_does_not_accept_truncated_long_numbers(self):
        code='8801117784508'
        self.assertEqual(fixture(barcode=code+'99')['barcodes'],[])
        self.assertEqual(fixture(barcode='880 1117 784508')['barcodes'],[code])
        self.assertFalse(db.valid_gtin('８８０１１１７７８４５０８'))

    def test_conflicting_barcode_rows_are_all_quarantined(self):
        rows=[fixture(),fixture(allergy='우유,대두 함유')]
        products,audit=build_catalog(rows);self.assertEqual(products,[]);self.assertEqual(len(audit['conflicting_barcodes']),1)
        self.assertTrue(all('conflicting_barcode_records' in r['reasons'] for r in audit['records']))

    def test_duplicate_source_is_one_product(self):
        row=fixture();products,audit=build_catalog([row,copy.deepcopy(row)])
        self.assertEqual(len(products),1);self.assertEqual(audit['duplicate_source_copies'],1)

    def test_bulk_barcode_does_not_conflict_with_manually_known_same_family(self):
        original=next(p for p in db.load_products() if p.id=='haccp-19870415003292-corn-160g-kr')
        p=original.model_copy(deep=True);p.id='bulk-same-family-fixture';p.match_policy='barcode_only';p.family=p.name;p.variant=None
        p.source.retrieved_at=datetime.now(timezone.utc)
        manual=[x for x in db.load_products() if x.source.kind=='manufacturer']
        text='오리온 꼬북칩 콘스프맛 160g'
        observation={'text':text,'normalized':db.normalized(text),'quantities':{(160.,'g')},'barcodes':p.barcodes}
        self.assertEqual(db.lookup(observation,[p,*manual])['status'],'matched')
        observation['text']+=' 초코츄러스맛';observation['normalized']=db.normalized(observation['text'])
        self.assertEqual(db.lookup(observation,[p,*manual])['status'],'conflict')

    def test_public_row_barcode_identity_and_unknown_allergen(self):
        products,audit=build_catalog([fixture()]);product=db.Product.model_validate(products[0])
        observation={'text':'시험제조사 시험 초코우유 200ml','normalized':db.normalized('시험제조사 시험 초코우유 200ml'),'quantities':{(200.,'ml')},'barcodes':[]}
        self.assertNotEqual(db.lookup(observation,[product])['status'],'matched')
        observation['barcodes']=product.barcodes;self.assertEqual(db.lookup(observation,[product])['status'],'matched')
        result=db.describe_catalog(products[0],Profile(allergens=['우유','땅콩']))
        self.assertEqual([r['decision'] for r in result['allergen_results']],['CONTAINS','UNKNOWN']);self.assertTrue(result['needs_additional_image'])
        self.assertIsNone(result['sugar']);self.assertEqual(products[0]['ingredients'],fixture()['ingredients_text'])

    def test_real_activated_rows_have_original_source_hash_and_no_code_collision(self):
        root=Path(__file__).resolve().parents[1];path=root/'data/products/haccp_source_records.json'
        if not path.exists():self.skipTest('Expansion not activated')
        sources=json.loads(path.read_text(encoding='utf-8'));products=[p for p in db.load_products() if p.review_method=='automated_public_record']
        self.assertGreater(len(products),100);codes=[]
        for p in products:
            self.assertTrue(p.require_label_verification);self.assertEqual(p.match_policy,'front_ocr_or_barcode');self.assertTrue(p.ingredients);self.assertTrue(p.allergy_text)
            raw=sources[p.source.sha256]['record'];digest=hashlib.sha256(json.dumps(raw,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
            self.assertEqual(p.source.sha256,digest);self.assertEqual(p.ingredients,raw['rawmtrl'].strip());self.assertEqual(p.allergy_text,raw['allergy'].strip())
            codes.extend(p.barcodes)
        self.assertEqual(len(codes),len(set(codes)))

if __name__=='__main__':unittest.main()
