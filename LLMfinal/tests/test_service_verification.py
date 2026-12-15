import hashlib,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image
from pydantic import ValidationError
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'src'),str(ROOT/'scripts')]
from eyes import verification as v,pipeline,baselines
from eyes.personalization import Profile
from eyes.cache_policy import CacheMissError
from eyes.gemini import GeminiError
from verify_current_service import FreeGate,compare,human_reference

def picture():
    stream=io.BytesIO();Image.new('RGB',(120,100),'yellow').save(stream,format='PNG');return stream.getvalue()

def payload(sha):
    return {'image_sha256':sha,'reviewer_name':'QA reviewer','prior_outputs_seen':True,'involved_in_development':True,
        'confirmed_directly':True,'allergens':[{'allergen':a,'decision':'UNKNOWN'} for a in ['우유','땅콩','밀']],
        'sugar':{'status':'UNKNOWN'}}

class OfflineGenerationTests(unittest.TestCase):
    def test_cache_only_extraction_stops_before_ocr_and_model(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(pipeline,'LOCAL',Path(directory)),patch.object(pipeline,'read_image') as ocr,patch.object(pipeline,'generate_observation') as model:
            with self.assertRaises(CacheMissError):pipeline.extract_image(picture(),allow_generation=False)
        ocr.assert_not_called();model.assert_not_called()

    def test_cache_only_baseline_stops_before_network(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(baselines,'LOCAL',Path(directory)),patch.object(baselines,'request_json') as request:
            with self.assertRaises(CacheMissError):baselines.run_baseline(picture(),'B1',Profile(),allow_generation=False)
        request.assert_not_called()

    def test_free_gate_hard_request_limit(self):
        gate=FreeGate(1);gate.original=Mock(return_value={'ok':True})
        with patch('verify_current_service.api_mode',return_value='free'):
            gate.call('models/test',{});
            with self.assertRaises(CacheMissError):gate.call('models/test',{})
        self.assertEqual(gate.original.call_count,1)

    def test_free_gate_never_uses_non_free_mode(self):
        gate=FreeGate(20);gate.original=Mock()
        with patch('verify_current_service.api_mode',return_value='cache'):
            with self.assertRaises(CacheMissError):gate.call('models/test',{})
        gate.original.assert_not_called();self.assertEqual(gate.attempts,0)

    def test_quota_failure_stops_later_requests(self):
        gate=FreeGate(20);gate.original=Mock(side_effect=GeminiError(429,'quota'))
        with patch('verify_current_service.api_mode',return_value='free'):
            with self.assertRaises(GeminiError):gate.call('models/test',{})
            with self.assertRaises(CacheMissError):gate.call('models/test',{})
        self.assertEqual(gate.attempts,1);self.assertTrue(gate.quota_stopped)

class ReviewStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);(self.root/'data/manifests').mkdir(parents=True)
        self.image=self.root/'label.png';self.image.write_bytes(picture());self.sha=hashlib.sha256(picture()).hexdigest()
        (self.root/'data/manifests/service_verification_v1.json').write_text(json.dumps({'samples':[{'id':'S001','name':'QA image','source_url':'https://example.com','source_type':'fixture','image_path':'label.png','image_sha256':self.sha}]}),encoding='utf-8')
        self.patches=[patch.object(v,'ROOT',self.root),patch.object(v,'LOCAL',self.root/'.local')]
        for item in self.patches:item.start()
    def tearDown(self):
        for item in self.patches:item.stop()
        self.temp.cleanup()

    def test_no_human_answers_created_automatically(self):
        self.assertIsNone(v.current('S001'));self.assertFalse((self.root/'.local').exists())

    def test_positive_requires_literal_quote(self):
        data=payload(self.sha);data['allergens'][0]['decision']='CONTAINS'
        with self.assertRaises(ValidationError):v.HumanReview.model_validate(data)

    def test_missing_confirmation_and_duplicate_material_rejected(self):
        data=payload(self.sha);data['confirmed_directly']=False
        with self.assertRaises(ValidationError):v.HumanReview.model_validate(data)
        data=payload(self.sha);data['allergens'][1]['allergen']='우유'
        with self.assertRaises(ValidationError):v.HumanReview.model_validate(data)

    def test_sugar_zero_needs_basis_and_unknown_is_null(self):
        with self.assertRaises(ValidationError):v.SugarReview(status='VERIFIED',value_g=0,quote='당류 0g')
        with self.assertRaises(ValidationError):v.SugarReview(status='UNKNOWN',value_g=0)
        self.assertEqual(v.SugarReview(status='VERIFIED',value_g=0,basis='100g당',quote='100g당 당류 0g').value_g,0)

    def test_review_revisions_and_developer_not_independent(self):
        first=v.save_review('S001',v.HumanReview.model_validate(payload(self.sha)))
        self.assertFalse(first['independent_human_self_reported'])
        self.assertEqual(first['reviewer_type'],'human_self_attested')
        with self.assertRaises(ValueError):v.save_review('S001',v.HumanReview.model_validate(payload(self.sha)))
        data=payload(self.sha);data['revision']=first['revision'];second=v.save_review('S001',v.HumanReview.model_validate(data))
        self.assertNotEqual(first['revision'],second['revision']);self.assertTrue((v.folder('S001')/(first['revision']+'.json')).exists())

    def test_changed_photo_or_unknown_id_cannot_be_reviewed(self):
        self.image.write_bytes(b'changed')
        with self.assertRaises(ValueError):v.save_review('S001',v.HumanReview.model_validate(payload(self.sha)))
        with self.assertRaises(ValueError):v.current('../../secret')

    def test_unperformed_physical_check_rejected(self):
        data={'reviewer_name':'QA','device':'mock','physical_product':'mock','checks':{x:'not_run' for x in v.PHYSICAL},'performed_directly':True}
        with self.assertRaises(ValidationError):v.PhysicalCheck.model_validate(data)

    def test_api_does_not_expose_answers_or_inference_before_review(self):
        import app
        from fastapi.testclient import TestClient
        client=TestClient(app.app)
        response=client.get('/api/verification');self.assertEqual(response.status_code,200);self.assertIsNone(response.json()['samples'][0]['review'])
        self.assertNotIn('allergen_results',response.text)
        self.assertEqual(client.put('/api/verification/reference/S001',json=payload(self.sha),headers={'Origin':'https://other.example'}).status_code,403)

    def make_suggestion_reference(self):
        folder=self.root/'data/annotations';folder.mkdir(exist_ok=True)
        ref={'image_sha256':self.sha,'allergens':{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'MAY_CONTAIN'},
            'allergen_quote':'우유 함유','precaution_quote':'밀을 사용한 제품과 같은 제조시설',
            'sugar':{'value_g':0,'basis_text':'100g당'},'sugar_quote':'100g당 당류 0g'}
        (folder/'assistant_reference_adjudication_v4.json').write_text(json.dumps({'rows':[{'id':'S001','views':{'full':ref}}]}),encoding='utf-8')

    def test_suggestion_is_not_exposure_or_human_gold(self):
        from eyes import verification_assist as assist
        self.make_suggestion_reference();value=assist.suggestion('S001')
        self.assertEqual(value['fields']['sugar']['value_g'],0)
        self.assertIsNone(assist.exposure('S001'));self.assertIsNone(v.current('S001'))

    def test_opt_in_exposure_does_not_save_review(self):
        from eyes import verification_assist as assist
        self.make_suggestion_reference();value=assist.begin('S001')
        self.assertEqual(assist.exposure('S001')['assistance_id'],value['assistance_id'])
        self.assertIsNone(v.current('S001'))

    def test_assisted_review_requires_four_explicit_checks(self):
        data=payload(self.sha);data.update(review_mode='assisted',assistance_id='a'*32,assisted_checks=['우유','땅콩','밀'])
        with self.assertRaises(ValidationError):v.HumanReview.model_validate(data)

    def test_assisted_save_cannot_claim_output_blind_or_independent(self):
        from eyes import verification_assist as assist
        self.make_suggestion_reference();shown=assist.begin('S001')
        data=payload(self.sha);data.update(prior_outputs_seen=False,involved_in_development=False,review_mode='assisted',assistance_id=shown['assistance_id'],assisted_checks=['우유','땅콩','밀','sugar'])
        saved=v.save_review('S001',v.HumanReview.model_validate(data))
        self.assertTrue(saved['prior_outputs_seen']);self.assertFalse(saved['independent_human_self_reported']);self.assertFalse(saved['output_blind_self_reported'])
        self.assertEqual(saved['assistance_source'],'assistant_reference_v4_nonblind')

    def test_manual_save_after_exposure_remains_nonblind(self):
        from eyes import verification_assist as assist
        self.make_suggestion_reference();assist.begin('S001');data=payload(self.sha);data.update(prior_outputs_seen=False,involved_in_development=False)
        saved=v.save_review('S001',v.HumanReview.model_validate(data))
        self.assertTrue(saved['prior_outputs_seen']);self.assertFalse(saved['independent_human_self_reported'])

    def test_unknown_assistance_id_is_not_accepted(self):
        data=payload(self.sha);data.update(review_mode='assisted',assistance_id='b'*32,assisted_checks=['우유','땅콩','밀','sugar'])
        with self.assertRaises(ValueError):v.save_review('S001',v.HumanReview.model_validate(data))
        self.assertIsNone(v.current('S001'))

    def test_unconfirmed_draft_is_restorable_but_never_gold(self):
        from eyes import verification_assist as assist
        data=assist.InputDraft(image_sha256=self.sha,client_id='c'*32,sequence=1,fields={'reviewer_name':'unfinished','allergens':[]})
        assist.save_draft('S001',data)
        self.assertEqual(assist.draft('S001')['fields']['reviewer_name'],'unfinished');self.assertIsNone(v.current('S001'))
        v.save_review('S001',v.HumanReview.model_validate(payload(self.sha)))
        self.assertIsNone(assist.draft('S001'))
        with self.assertRaises(ValueError):assist.save_draft('S001',data)

    def test_draft_does_not_accept_confirmation_and_ignores_old_sequence(self):
        from eyes import verification_assist as assist
        base={'image_sha256':self.sha,'client_id':'d'*32}
        with self.assertRaises(ValidationError):assist.InputDraft(**base,sequence=1,fields={'confirmed_directly':True})
        assist.save_draft('S001',assist.InputDraft(**base,sequence=2,fields={'notes':'new'}))
        result=assist.save_draft('S001',assist.InputDraft(**base,sequence=1,fields={'notes':'old'}))
        self.assertTrue(result['ignored_older']);self.assertEqual(assist.draft('S001')['fields']['notes'],'new')

    def test_assistance_route_is_explicit_and_same_origin_only(self):
        import app
        from fastapi.testclient import TestClient
        self.make_suggestion_reference();client=TestClient(app.app)
        self.assertEqual(client.post('/api/verification/assistance/S001',headers={'Origin':'https://other.example'}).status_code,403)
        result=client.post('/api/verification/assistance/S001')
        self.assertEqual(result.status_code,200);self.assertIn('assistance_id',result.json())
        self.assertIsNone(v.current('S001'))

class VerificationMetricTests(unittest.TestCase):
    def test_paired_denominator_excludes_missing_method(self):
        refs={'S001':{'allergens':{'우유':'UNKNOWN'},'sugar':{'value_g':None}}}
        rows=[{'id':'S001','method':'A','status':'complete','output':{'allergen_results':[],'speech':''}},
              {'id':'S001','method':'B','status':'error'}]
        result=compare(rows,refs,{'allergens':['우유']},['A','B'])
        self.assertEqual(result['paired_products'],0);self.assertIsNone(result['methods']['A'])

    def test_ambiguous_annotation_excluded_not_counted_correct(self):
        data=payload('a'*64);data['allergens'][0]['decision']='UNSCORABLE';ref=human_reference(data)
        self.assertFalse(ref['allergen_scoreable']['우유']);self.assertTrue(ref['allergen_scoreable']['땅콩'])

if __name__=='__main__':unittest.main()
