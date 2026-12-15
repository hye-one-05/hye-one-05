import io,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image,ImageDraw
from eyes.ingredient_rows import row_windows,read_ingredient_rows,VERSION
from eyes.evidence import check_observation
from eyes.pipeline import verify_with_detail
from test_label_evidence import observation,row


def image_bytes():
    image=Image.new('RGB',(600,240),'white');draw=ImageDraw.Draw(image)
    for y in [50,85,120]:
        for x in range(30,520,20):draw.rectangle((x,y,x+9,y+18),fill='black')
    draw.line((550,0,550,239),fill='black',width=2)
    return image


class IngredientRowTests(unittest.TestCase):
    def test_unheaded_or_low_confidence_image_has_no_regions(self):
        image=image_bytes()
        self.assertEqual(row_windows(image,[]),[])
        h=row('원재료명',20,20,90);h['confidence']=.69
        self.assertEqual(row_windows(image,[h]),[])

    def test_windows_stay_inside_image_and_stop_at_border(self):
        image=image_bytes();windows=row_windows(image,[row('원재료명',20,20,90)])
        self.assertTrue(windows);self.assertLessEqual(len(windows),48)
        for w in windows:
            x0,y0,x1,y1=w['box'];self.assertTrue(0<=x0<x1<=550);self.assertTrue(0<=y0<y1<=240)
        self.assertTrue(any(w['partial_left'] for w in windows));self.assertTrue(any(w['partial_right'] for w in windows))

    def test_dark_background_is_not_segmented_as_black_text(self):
        self.assertEqual(row_windows(Image.new('RGB',(600,240),'black'),[row('원재료명',20,20,90)]),[])

    def test_one_pixel_gap_between_dense_rows_is_preserved(self):
        image=Image.new('RGB',(600,180),'white');draw=ImageDraw.Draw(image)
        for y in [50,70,90]:
            for x in range(30,520,20):draw.rectangle((x,y,x+9,y+18),fill='black')
        windows=row_windows(image,[row('원재료명',20,20,90)])
        self.assertEqual(len(set((w['box'][1],w['box'][3]) for w in windows)),3)

    def test_touching_rows_split_only_at_low_ink_valley(self):
        image=Image.new('RGB',(600,180),'white');draw=ImageDraw.Draw(image)
        for y in [50,70]:
            for x in range(30,520,20):draw.rectangle((x,y,x+9,y+18),fill='black')
        draw.rectangle((200,68,208,71),fill='black')
        windows=row_windows(image,[row('원재료명',20,20,90)])
        self.assertEqual(len(set((w['box'][1],w['box'][3]) for w in windows)),2)

    def test_recognition_keeps_original_coordinates_and_caches(self):
        image=image_bytes();buffer=io.BytesIO();image.save(buffer,'PNG');data=buffer.getvalue()
        recognizer=Mock();recognizer.predict.return_value=[{'rec_text':'설탕,땅콩버터,','rec_score':.98}]
        with tempfile.TemporaryDirectory() as folder,patch('eyes.ingredient_rows.LOCAL',Path(folder)),patch('eyes.ingredient_rows._load_recognizer',return_value=recognizer):
            result=read_ingredient_rows(data,[row('원재료명',20,20,90)])
            self.assertEqual(result['lines'][0]['pass_id'],VERSION)
            self.assertEqual(result['coordinate_space'],'normalized_input_pixels')
            self.assertTrue(read_ingredient_rows(data,[row('원재료명',20,20,90)])['cache_hit']);recognizer.predict.assert_called_once()

    def test_cropped_word_edges_do_not_create_milk_or_wheat(self):
        o=observation();o['ingredient_mentions']=[{'ingredient_text':'밀가루','source_kind':'ingredient_table','evidence_text':'밀가루','percent':None}]
        for text,flags in [('밀가루,설탕',{'partial_left':True}),('설탕,밀가루',{'partial_right':True})]:
            line={**row(text,20,60),**flags}
            r=check_observation(o,{'lines':[row('원재료명',20,20)],'ingredient_lines':[line]},'test')
            self.assertEqual(r['allergens'],[])

    def test_whole_token_inside_overlap_is_supported(self):
        o=observation();o['ingredient_mentions']=[{'ingredient_text':'땅콩버터','source_kind':'ingredient_table','evidence_text':'땅콩버터','percent':None}]
        line={**row('설탕,땅콩버터,소금',20,60),'partial_left':True,'partial_right':True}
        r=check_observation(o,{'lines':[row('원재료명',20,20)],'ingredient_lines':[line]},'test')
        self.assertEqual(r['allergens'][0]['allergen'],'땅콩')

    def test_row_recognition_cannot_supply_formal_notice(self):
        o=observation();o['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유 함유'}]
        r=check_observation(o,{'lines':[],'ingredient_lines':[row('우유 함유',20,60)]},'test')
        self.assertEqual(r['allergens'],[])

    def test_supported_rows_skip_slow_grid_and_are_reused(self):
        o=observation();o['ingredient_mentions']=[{'ingredient_text':'땅콩버터','source_kind':'ingredient_table','evidence_text':'땅콩버터','percent':None}]
        fact={'observation':o,'image_id':'test','ocr':{'engine':'paddle','lines':[row('원재료명',20,20)]}}
        response={'lines':[row('설탕,땅콩버터,소금',20,60)],'latency_seconds':1}
        with patch('eyes.pipeline.read_ingredient_rows',return_value=response) as reader,patch('eyes.pipeline.read_image',side_effect=AssertionError('grid unnecessary')):
            result=verify_with_detail(fact,b'test');self.assertEqual(result['verified']['allergens'][0]['allergen'],'땅콩')
            verify_with_detail(result,b'test');reader.assert_called_once()


if __name__=='__main__':unittest.main()
