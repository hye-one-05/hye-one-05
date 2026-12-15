import copy,io,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image,ImageDraw
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'src'),str(Path(__file__).resolve().parent)]
from test_label_evidence import observation,row
from eyes.evidence import check_observation
from eyes.personalization import Profile,describe
from eyes.narration import refine
from eyes.allergen_rows import warning_regions,warning_windows,read_allergen_rows,VERSION
from eyes.pipeline import verify_with_detail


class CommonVariantTests(unittest.TestCase):
    def setUp(self):
        self.o=observation();self.o['variant_ambiguous']=True
        self.lines=[row('알러지 성분',0,0,120),row('기본맛:우유,대두 함유',150,30),row('다른맛:밀,우유,대두 함유',150,60)]

    def verify(self,lines=None):return check_observation(self.o,{'lines':lines or self.lines},'image')

    def test_only_common_allergens_survive_variant_ambiguity(self):
        v=self.verify();self.assertTrue(v['variant_ambiguous'])
        self.assertEqual({x['allergen'] for x in v['allergens']},{'우유','대두'})
        self.assertTrue(all(x['source_kind']=='variant_common' for x in v['allergens']))
        result=describe([v],Profile(allergens=['우유','밀']))
        self.assertEqual({x['allergen']:x['decision'] for x in result['allergen_results']},{'우유':'CONTAINS','밀':'UNKNOWN'})
        self.assertTrue(result['needs_additional_image'])

    def test_unreadable_third_variant_prevents_false_common_fact(self):
        lines=copy.deepcopy(self.lines)+[row('세번째:우유 함유',150,90)];lines[-1]['confidence']=.4
        self.assertEqual(self.verify(lines)['allergens'],[])
        lines[-1]['polygon']=[[150,500],[650,500],[650,530],[150,530]]
        self.assertEqual(self.verify(lines)['allergens'],[])

    def test_negated_or_incomplete_variant_list_is_not_used(self):
        for text in ['다른맛:우유 미함유','다른맛:우유','다른맛:알 수 없는 정보 함유']:
            lines=copy.deepcopy(self.lines);lines[-1]['text']=text
            self.assertEqual(self.verify(lines)['allergens'],[])

    def test_contains_and_precaution_are_not_treated_as_identical(self):
        lines=copy.deepcopy(self.lines);lines[-1]['text']='다른맛:우유,대두 혼입가능'
        self.assertEqual(self.verify(lines)['allergens'],[])

    def test_incomplete_passes_cannot_be_joined_to_make_common_fact(self):
        lines=[{**self.lines[0],'pass_id':'a'},{**self.lines[1],'pass_id':'a'},
               {**self.lines[0],'pass_id':'b'},{**self.lines[2],'pass_id':'b'}]
        self.assertEqual(self.verify(lines)['allergens'],[])

    def test_identity_conflict_blocks_common_fact(self):
        self.o['identity_conflict']=True;self.assertEqual(self.verify()['allergens'],[])

    def test_final_narration_keeps_common_scope_and_requests_variant(self):
        v=self.verify();profile=Profile(allergens=['우유','밀'])
        result=refine(describe([v],profile),profile,[{'image_id':'image','ocr':{'lines':self.lines}}])
        self.assertIn('모든 맛의 표시',result['speech']);self.assertIn('공통으로',result['speech'])
        self.assertIn('상품의 정확한 맛',result['speech'])
        self.assertEqual(result['speech'].count('주의해 주세요'),1)
        self.assertNotIn('밀의 함유 표시를 확인',result['speech'])


class WarningPanelTests(unittest.TestCase):
    def picture(self):
        image=Image.new('RGB',(400,400),'white');draw=ImageDraw.Draw(image)
        draw.line((20,0,20,399),fill='black',width=2);draw.line((260,0,260,399),fill='black',width=2)
        for y in [60,80,100]:
            for x in [40,100,160]:draw.rectangle((x,y,x+15,y+10),fill='black')
        return image

    def test_panel_requires_borders_and_recognized_anchor(self):
        image=self.picture();anchor=row('품목보고번호',30,30,120,20)
        self.assertEqual(len(warning_regions(image,[anchor])),1)
        self.assertEqual(warning_regions(Image.new('RGB',(400,400),'white'),[anchor]),[])
        self.assertEqual(warning_regions(image,[{**anchor,'text':'영양정보'}]),[])

    def test_row_recognition_keeps_coordinates_and_is_cached(self):
        image=self.picture();stream=io.BytesIO();image.save(stream,'PNG');data=stream.getvalue()
        anchor=row('품목보고번호',30,30,120,20);regions=warning_regions(image,[anchor]);windows=warning_windows(image,regions)
        self.assertTrue(windows);reader=Mock();reader.predict.return_value=[{'rec_text':'밀,땅콩 혼입가능','rec_score':.99} for w in windows]
        with tempfile.TemporaryDirectory() as temp,patch('eyes.allergen_rows.LOCAL',Path(temp)),patch('eyes.allergen_rows._load_recognizer',return_value=reader):
            result=read_allergen_rows(data,[anchor]);self.assertTrue(read_allergen_rows(data,[anchor])['cache_hit'])
        self.assertEqual(result['coordinate_space'],'normalized_input_pixels');self.assertEqual(result['lines'][0]['pass_id'],VERSION+'-0')
        self.assertGreaterEqual(result['lines'][0]['polygon'][0][0],20);reader.predict.assert_called_once()

    def test_warning_rows_cannot_supply_a_material_only_present_in_model_quote(self):
        o=observation();o['allergen_declarations']=[{'allergen':'땅콩','kind':'MAY_CONTAIN','evidence_text':'밀,땅콩 혼입가능'}]
        v=check_observation(o,{'lines':[],'allergen_lines':[row('밀 혼입가능',20,20)]},'test')
        self.assertEqual(v['allergens'],[])

    def test_pipeline_reuses_warning_pass_without_calling_vlm(self):
        o=observation();o['allergen_declarations']=[{'allergen':'땅콩','kind':'MAY_CONTAIN','evidence_text':'땅콩 혼입가능'}]
        fact={'observation':o,'image_id':'test','ocr':{'engine':'paddle','lines':[],'detail_lines':[]}}
        with patch('eyes.pipeline.read_allergen_rows',return_value={'lines':[row('땅콩 혼입가능',20,20)],'latency_seconds':1}) as reader,patch('eyes.pipeline.generate_observation',side_effect=AssertionError('no VLM')):
            result=verify_with_detail(fact,b'pixels');verify_with_detail(result,b'pixels')
        self.assertEqual(result['verified']['allergens'][0]['kind'],'MAY_CONTAIN');reader.assert_called_once()


if __name__=='__main__':unittest.main()
