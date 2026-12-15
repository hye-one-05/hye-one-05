import copy
import io
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from eyes.identity import identity_view, exact_visual_link
from eyes.personalization import Profile, describe, product_link
from eyes.pipeline import analyze, describe_facts


def png(image):
    out = io.BytesIO(); image.save(out, 'PNG'); return out.getvalue()


def textured_pair():
    rng = random.Random(2084)
    small = Image.frombytes('RGB', (140, 140), rng.randbytes(140 * 140 * 3))
    large = Image.new('RGB', (220, 180), 'white'); large.paste(small, (60, 20))
    return small, large


def verified(image_id, name=None, **extra):
    return {'image_id': image_id, 'values': {'product_name': name}, 'allergens': [],
            'sugar': None, 'evidence': [], **extra}


class VisualIdentityTests(unittest.TestCase):
    def setUp(self):
        admin_folder = tempfile.TemporaryDirectory()
        self.addCleanup(admin_folder.cleanup)
        admin_local = patch('eyes.admin_store.LOCAL', Path(admin_folder.name))
        admin_local.start()
        self.addCleanup(admin_local.stop)
        self.small, self.large = textured_pair()
        self.link = exact_visual_link(png(self.small), png(self.large), ['a', 'b'])

    def test_entire_crop_is_required_and_position_is_recorded(self):
        self.assertEqual(self.link['box_in_parent'], [60, 20, 140, 140])
        self.assertEqual(self.link['child_index'], 0)

    def test_one_changed_pixel_is_not_an_exact_match(self):
        changed = self.small.copy(); changed.putpixel((139, 139), (0, 0, 0))
        self.assertIsNone(exact_visual_link(png(changed), png(self.large), ['a', 'b']))

    def test_uniform_region_is_not_identity(self):
        self.assertIsNone(exact_visual_link(png(Image.new('RGB',(140,140),'white')), png(Image.new('RGB',(220,180),'white')), ['a','b']))

    def test_small_shared_logo_is_not_identity(self):
        big = Image.new('RGB', (700, 500), 'white'); big.paste(self.small, (20,20))
        self.assertIsNone(exact_visual_link(png(self.small), png(big), ['a','b']))

    def test_unsupported_name_can_use_bound_pixel_evidence(self):
        result = product_link(verified('a'), verified('b','상품A'), self.link)
        self.assertTrue(result['matched'])
        self.assertEqual(result['reason'], 'exact_visual_overlap')

    def test_known_different_names_still_block(self):
        self.assertFalse(product_link(verified('a','감자칩'), verified('b','고구마칩'), self.link)['matched'])

    def test_quantities_still_block_even_when_name_is_unknown(self):
        first = verified('a'); second = verified('b')
        first['values']['net_quantity'] = '80g'; second['values']['net_quantity'] = '167g'
        self.assertEqual(product_link(first, second, self.link)['reason'], 'quantity_conflict')

    def test_explicit_ambiguity_and_identity_conflict_still_block(self):
        for flag in ['variant_ambiguous','identity_conflict']:
            self.assertFalse(product_link(verified('a', **{flag:True}), verified('b'), self.link)['matched'])

    def test_evidence_for_other_images_cannot_be_reused(self):
        self.assertFalse(product_link(verified('another'), verified('b'), self.link)['matched'])

    def test_visual_link_does_not_invent_product_name_or_absence(self):
        second = verified('b'); second['allergens'] = [{'allergen':'우유','kind':'CONTAINS'}]
        result = describe([verified('a'),second], Profile(allergens=['우유','땅콩']), True, self.link)
        self.assertIsNone(result['product_name'])
        self.assertEqual([x['decision'] for x in result['allergen_results']], ['CONTAINS','UNKNOWN'])

    def test_profile_change_reuses_same_visual_connection(self):
        facts = [{'image_id':'a','verified':verified('a'),'identity_view':identity_view(png(self.small))},
                 {'image_id':'b','verified':verified('b'),'identity_view':identity_view(png(self.large))}]
        for profile in [Profile(allergens=['우유']), Profile(allergens=['땅콩'])]:
            self.assertFalse(describe_facts(facts, profile)['merge_blocked'])

    def test_third_image_rejected_before_model_call(self):
        with patch('eyes.pipeline.extract_image') as extract:
            with self.assertRaises(ValueError): analyze(b'invalid', Profile(), [{},{}])
            extract.assert_not_called()

    def test_upload_additional_image_and_rephrase_keep_the_connection(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from app import app
        client = TestClient(app)
        def fact(image_id, image, name=None):
            return {'image_id':image_id,'verified':verified(image_id,name),
                    'image_meta':{'size':list(image.size)},'ocr':{'lines':[]},
                    'cache_hit':True,'latency_seconds':0}
        first = fact('a',self.small)
        second = fact('b',self.large,'상품A')
        second['verified']['allergens'] = [{'allergen':'우유','kind':'CONTAINS'}]
        # Both inputs explicitly exercise the existing label-extraction path;
        # a blank initial product view now requests a label without extraction.
        with patch('eyes.shopping.read_image',return_value={'lines':[{'text':'원재료','confidence':.99}]}),patch('eyes.pipeline.extract_image', side_effect=[first,second]) as extraction:
            a=client.post('/api/analyze',files={'image':('a.png',png(self.small),'image/png')},data={'profile':'{"allergens":["우유"]}'})
            self.assertEqual(a.status_code,200)
            b=client.post('/api/analyze',files={'image':('b.png',png(self.large),'image/png')},data={'profile':'{"allergens":["우유"]}','previous_id':a.json()['analysis_id']})
            self.assertEqual(b.status_code,200)
            self.assertEqual(b.json()['image_link']['reason'],'exact_visual_overlap')
            self.assertEqual(b.json()['allergen_results'][0]['decision'],'CONTAINS')
            c=client.post('/api/rephrase',json={'analysis_id':b.json()['analysis_id'],'profile':{'allergens':['땅콩']}})
            self.assertEqual(c.status_code,200)
            self.assertTrue(c.json()['image_link']['matched'])
            self.assertEqual(c.json()['allergen_results'][0]['decision'],'UNKNOWN')
            self.assertNotIn('"identity_view":',b.text+c.text)
            third=client.post('/api/analyze',files={'image':('c.png',png(self.large),'image/png')},data={'profile':'{"allergens":["우유"]}','previous_id':b.json()['analysis_id']})
            self.assertEqual(third.status_code,400)
            self.assertEqual(extraction.call_count,2)


if __name__ == '__main__': unittest.main()
