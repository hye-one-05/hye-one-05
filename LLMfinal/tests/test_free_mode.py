import os,unittest,io,tempfile,json,hashlib
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from eyes.config import api_generation_enabled,api_mode,PaidApiDisabledError,MODEL
from eyes.gemini import request_json
from eyes.pipeline import extract_image
from eyes import budget


class FreeModeTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.local=Path(self.folder.name)
        self.policy_patch=patch('eyes.config.LOCAL',self.local);self.policy_patch.start()
        self.addCleanup(self.policy_patch.stop);self.addCleanup(self.folder.cleanup)

    def policy(self,**values):
        data={'api_mode':'free','free_tier_confirmed_by_user':True,'model':MODEL,'credential_sha256':hashlib.sha256(b'test-placeholder').hexdigest()};data.update(values)
        (self.local/'runtime_policy.json').write_text(json.dumps(data),encoding='utf-8')

    def test_generation_default_blocked_before_credentials_budget_or_network(self):
        with patch.dict(os.environ,{},clear=True),patch('eyes.gemini.load_gemini_api_key') as key,patch('eyes.gemini.reserve') as reserve,patch('eyes.gemini.urllib.request.build_opener') as network:
            self.assertFalse(api_generation_enabled())
            with self.assertRaises(PaidApiDisabledError):request_json('models/gemini-test:generateContent',{})
            key.assert_not_called();reserve.assert_not_called();network.assert_not_called()

    def test_paid_environment_flag_cannot_enable_a_paid_mode(self):
        for value in ['0','false','1','true','yes']:
            with patch.dict(os.environ,{'EYES_ALLOW_PAID_API':value}):self.assertFalse(api_generation_enabled())
        self.policy(api_mode='paid');self.assertEqual(api_mode(),'cache')

    def test_new_image_is_blocked_before_ocr_or_generation(self):
        data=io.BytesIO();Image.new('RGB',(100,100),'white').save(data,'PNG')
        with patch('eyes.pipeline.LOCAL',self.local),patch('eyes.pipeline.read_image') as ocr,patch('eyes.pipeline.generate_observation') as generate:
            with self.assertRaises(PaidApiDisabledError):extract_image(data.getvalue())
            ocr.assert_not_called();generate.assert_not_called()

    def test_user_confirmation_is_bound_to_the_current_key(self):
        self.policy()
        with patch('eyes.credentials.load_gemini_api_key',return_value='test-placeholder'):self.assertEqual(api_mode(),'free')
        with patch('eyes.credentials.load_gemini_api_key',return_value='different-key'):self.assertEqual(api_mode(),'cache')
        self.policy(free_tier_confirmed_by_user=False)
        with patch('eyes.credentials.load_gemini_api_key',return_value='test-placeholder'):self.assertEqual(api_mode(),'cache')

    def test_free_responses_and_failures_never_add_a_charge_estimate(self):
        with patch('eyes.budget.LOCAL',self.local):
            before=budget.summary()
            for usage,rejected in [({'promptTokenCount':9999,'candidatesTokenCount':500},False),(None,False),(None,True)]:
                ticket=budget.reserve(free=True);budget.settle(ticket,usage,rejected)
            after=budget.summary()
            self.assertEqual(after['estimated_krw'],before['estimated_krw']);self.assertEqual(after['reserved_krw'],before['reserved_krw'])
            self.assertEqual(after['free_generation_attempts'],3)

    def test_daily_free_limit_stops_before_an_extra_request(self):
        with patch('eyes.budget.LOCAL',self.local),patch('eyes.budget.FREE_DAILY_CALL_LIMIT',2):
            budget.reserve(free=True);budget.reserve(free=True)
            with self.assertRaises(budget.BudgetError):budget.reserve(free=True)
            self.assertEqual(budget.summary()['free_generation_attempts'],2)


if __name__=='__main__':unittest.main()
