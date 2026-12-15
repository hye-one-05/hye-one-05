"""Keep the displayed image aligned with the single-image front retry facts."""
import io,sys,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import app as api
from eyes.imaging import prepare_image
from eyes.personalization import Profile


def photo(color):
    stream=io.BytesIO();Image.new('RGB',(300,240),color).save(stream,'PNG');return stream.getvalue()


class FrontRetakeImageTests(unittest.TestCase):
    def test_retake_replaces_the_prior_photo_with_its_current_fact(self):
        old=photo('blue');new=photo('yellow');normalized,_=prepare_image(new)
        previous={'facts':[{'image_id':'old','is_capture_request':True}],'images':[old]}
        facts=[{'image_id':'new'}]
        with patch('app.retrieve_session',return_value=previous),patch('app.analyze',return_value=({'analysis_id':'retake-test','front_retake':True},facts)),patch('app.remember_session') as remember:
            api._perform_analysis(new,Profile(),'old-analysis','owner')
        self.assertEqual(remember.call_args.args,('retake-test',facts,[normalized]))

    def test_label_addition_still_keeps_both_photo_positions(self):
        old=photo('blue');new=photo('yellow');normalized,_=prepare_image(new)
        previous={'facts':[{'image_id':'old'}],'images':[old]};facts=[{'image_id':'old'},{'image_id':'new'}]
        with patch('app.retrieve_session',return_value=previous),patch('app.analyze',return_value=({'analysis_id':'label-test'},facts)),patch('app.remember_session') as remember:
            api._perform_analysis(new,Profile(),'old-analysis','owner')
        self.assertEqual(remember.call_args.args,('label-test',facts,[old,normalized]))


if __name__=='__main__':unittest.main()
