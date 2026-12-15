import unittest,io,tempfile
import os
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch
from eyes.gemini import generate_observation,GeminiError
from eyes.budget import BudgetError
from eyes import budget


class ProviderRecoveryTests(unittest.TestCase):
    def call(self):return generate_observation('gemini-test','test-image','test-prompt',{})

    def test_503_then_success_once_and_bounded_delay(self):
        with patch('eyes.gemini.request_json',side_effect=[GeminiError(503,'unavailable'),{'ok':True}]) as request,patch('eyes.gemini.time.sleep') as sleep,patch('eyes.gemini.random.uniform',return_value=.5):
            result=self.call();self.assertTrue(result['ok']);self.assertEqual(request.call_count,2)
            sleep.assert_called_once_with(2.5);self.assertEqual(result['_eyes_request_attempts'][0]['http_status'],503)
            self.assertEqual(request.call_args.kwargs['timeout'],45)

    def test_two_503_stop_and_keep_each_attempt(self):
        with patch('eyes.gemini.request_json',side_effect=GeminiError(503,'unavailable')) as request,patch('eyes.gemini.time.sleep') as sleep:
            with self.assertRaises(GeminiError) as error:self.call()
            self.assertEqual(request.call_count,2);self.assertEqual(len(error.exception.attempts),2);self.assertEqual(sleep.call_count,1)

    def test_quota_auth_invalid_and_uncertain_network_are_not_retried(self):
        for code in [429,400,401,403,None]:
            with self.subTest(code=code),patch('eyes.gemini.request_json',side_effect=GeminiError(code,'test')) as request,patch('eyes.gemini.time.sleep') as sleep:
                with self.assertRaises(GeminiError):self.call()
                self.assertEqual(request.call_count,1);sleep.assert_not_called()

    def test_no_retry_after_success(self):
        with patch('eyes.gemini.request_json',return_value={'ok':True}) as request:
            self.assertEqual(len(self.call()['_eyes_request_attempts']),1);request.assert_called_once()

    def test_budget_denial_stops_second_request(self):
        with patch('eyes.gemini.request_json',side_effect=[GeminiError(503,'busy'),BudgetError('budget')]) as request,patch('eyes.gemini.time.sleep'):
            with self.assertRaises(BudgetError):self.call()
            self.assertEqual(request.call_count,2)

    def test_actual_transport_boundary_reserves_each_attempt(self):
        error=HTTPError('https://example.invalid',503,'busy',{},io.BytesIO(b'{"error":{"message":"busy"}}'))
        response=io.BytesIO(b'{"usageMetadata":{"promptTokenCount":10,"candidatesTokenCount":5}}')
        with tempfile.TemporaryDirectory() as folder,patch('eyes.gemini.api_generation_enabled',return_value=True),patch('eyes.budget.LOCAL',Path(folder)),patch('eyes.gemini.load_gemini_api_key',return_value='test-placeholder'),patch('eyes.gemini.urllib.request.build_opener') as opener,patch('eyes.gemini.time.sleep'):
            opener.return_value.open.side_effect=[error,response]
            result=self.call();self.assertEqual(len(result['_eyes_request_attempts']),2)
            self.assertEqual(budget.summary()['reserved_krw'],0)
            self.assertEqual(budget.summary()['generation_attempts'],3) # legacy seed plus two new calls
            with budget.database() as db:
                states=[r[0] for r in db.execute("SELECT state FROM requests WHERE id!='legacy-smoke-20261120'")]
            self.assertCountEqual(states,['free_uncertain','free_complete'])


if __name__=='__main__':unittest.main()
