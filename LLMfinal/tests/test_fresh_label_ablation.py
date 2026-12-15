"""Synthetic runner tests: no real OCR, provider, credentials or shared ledger."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import run_fresh_label_ablation as runner
from eyes.budget import BudgetError
from eyes.gemini import GeminiError


class FreshLabelAblationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'src/eyes').mkdir(parents=True)
        (self.root / 'src/eyes/frozen.py').write_text('# test source\n', encoding='utf-8')
        (self.root / 'prompts').mkdir()
        (self.root / 'prompts/extract_product_v2.txt').write_text('synthetic prompt', encoding='utf-8')
        (self.root / 'input.png').write_bytes(b'original-synthetic-input')
        self.protocol = {
            'profile': {'allergens': ['우유']},
            'references_frozen_before_inference': True,
            'reference_provenance': {'reviewer_type': 'AI_assistant_visual',
                                     'independent_human_reviewed': False, 'output_blind': False},
            'cases': [{'id': 'N01', 'path': 'input.png',
                       'image_sha256': hashlib.sha256(b'original-synthetic-input').hexdigest(),
                       'reference': {'allergens': {'우유': 'UNKNOWN'}, 'secret_reference': 'NEVER_SEND_REFERENCE'}}]
        }
        self.protocol_path = self.root / 'protocol.json'
        self.save_protocol()
        self.ocr = {'engine': 'synthetic-ocr', 'lines': [{'id': 'L001', 'text': '우유 함유', 'confidence': .99}],
                    'detail_lines': [{'id': 'D001', 'text': 'extra detail must not pass'}],
                    'cache_hit': False, 'latency_seconds': .1}
        self.meta = {'sha256': hashlib.sha256(b'normalized').hexdigest(), 'size': [10, 10],
                     'original_size': [10, 10], 'coordinate_space': 'normalized_input_pixels'}
        self.root_patch = patch.object(runner, 'ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def save_protocol(self):
        self.protocol_path.write_text(json.dumps(self.protocol, ensure_ascii=False), encoding='utf-8')

    def output(self, name='run'):
        return self.root / 'experiments' / name

    def synthetic_run(self, *, limit=0, responses=None, fake_model=None):
        order = []

        def rules(ocr, image_id, profile):
            order.append(runner.label_ablation.METHODS[0])
            return {'output': {'speech': 'synthetic'}, 'observation': {}, 'verified': {}}

        def model(method, image, ocr, image_id, profile, **kwargs):
            order.append(method)
            self.assertEqual(image, b'normalized')
            self.assertEqual(kwargs, {'allow_generation': True, 'timeout': 45})
            self.assertNotIn('detail_lines', ocr)
            self.assertNotIn('NEVER_SEND_REFERENCE', json.dumps(ocr, ensure_ascii=False))
            received = runner.gemini.request_json('models/gemini-test:generateContent',
                                                  {'synthetic': True}, timeout=45)
            if fake_model:
                return fake_model(method, received)
            return {'output': {'speech': 'synthetic'}, 'raw_response': received}

        with patch.object(runner, 'prepare_image', return_value=(b'normalized', self.meta)) as normalize, \
             patch.object(runner, 'read_image', return_value=copy.deepcopy(self.ocr)) as ocr, \
             patch.object(runner.label_ablation, 'run_rules', side_effect=rules) as rules_mock, \
             patch.object(runner.label_ablation, 'run_model', side_effect=model) as model_mock, \
             patch.object(runner, 'api_mode', return_value='free') as mode, \
             patch.object(runner, 'budget_summary', return_value={'free_calls_today_utc': 0}) as ledger, \
             patch.object(runner.gemini, 'request_json', side_effect=responses,
                          return_value={'synthetic_response': True}) as transport:
            result = runner.run(self.protocol_path, self.output(),
                                allow_free_generation=bool(limit), max_new_calls=limit)
            return result, order, normalize.call_count, ocr.call_count, transport.call_count, model_mock.call_count, ledger.call_count, mode.call_count

    def test_prepare_only_never_reads_ocr_provider_credentials_or_ledger(self):
        with patch.object(runner, 'prepare_image') as normalize, \
             patch.object(runner, 'read_image') as ocr, \
             patch.object(runner, 'api_mode') as mode, \
             patch.object(runner, 'budget_summary') as ledger, \
             patch.object(runner.gemini, 'request_json') as transport:
            result = runner.run(self.protocol_path, self.output(), prepare_only=True)
        self.assertEqual(result['status'], 'prepared_not_executed')
        for mock in [normalize, ocr, mode, ledger, transport]:
            mock.assert_not_called()
        frozen = json.loads((self.output() / 'frozen_protocol.json').read_text(encoding='utf-8'))
        self.assertFalse(frozen['cases'][0]['reference_provenance']['independent_human_reviewed'])

    def test_changed_input_is_rejected_before_any_inference_and_output(self):
        (self.root / 'input.png').write_bytes(b'changed')
        with patch.object(runner, 'read_image') as ocr, patch.object(runner.gemini, 'request_json') as transport:
            with self.assertRaisesRegex(ValueError, 'original image changed'):
                runner.run(self.protocol_path, self.output())
        ocr.assert_not_called()
        transport.assert_not_called()
        self.assertFalse(self.output().exists())

    def test_reference_and_nonindependence_flags_are_mandatory(self):
        for key in ['reference', 'reference_provenance']:
            value = copy.deepcopy(self.protocol)
            if key == 'reference':
                del value['cases'][0][key]
            else:
                del value[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                runner.validate_protocol(value)

    def test_ai_or_exposed_reference_cannot_claim_independent_human_gold(self):
        for reviewer, blind in [('AI_assistant', True), ('human_self_report', False)]:
            value = copy.deepcopy(self.protocol)
            value['reference_provenance'].update(reviewer_type=reviewer, independent_human_reviewed=True, output_blind=blind)
            with self.subTest(reviewer=reviewer), self.assertRaisesRegex(ValueError, 'independent human'):
                runner.validate_protocol(value)

    def test_image_paths_cannot_escape_project(self):
        value = copy.deepcopy(self.protocol)
        value['cases'][0]['path'] = '../outside.png'
        with self.assertRaisesRegex(ValueError, 'inside the project'):
            runner.validate_protocol(value)

    def test_default_only_runs_local_rules_and_keeps_model_unavailability(self):
        result, order, normalizations, ocr_calls, calls, models, ledger_calls, mode_calls = self.synthetic_run()
        self.assertEqual(order, [runner.label_ablation.METHODS[0]])
        self.assertEqual((normalizations, ocr_calls, calls, models, ledger_calls, mode_calls), (1, 1, 0, 0, 0, 0))
        self.assertEqual(result['new_physical_calls'], 0)
        self.assertEqual(result['methods'][runner.label_ablation.METHODS[2]]['statuses'], {'unavailable_without_generation': 1})
        self.assertEqual(result['paired_A_C_ids'], [])

    def test_two_cases_share_one_base_ocr_each_and_counterbalance_model_order(self):
        second = copy.deepcopy(self.protocol['cases'][0]); second['id'] = 'N02'
        self.protocol['cases'].append(second); self.save_protocol()
        result, order, normalizations, ocr_calls, calls, models, _, _ = self.synthetic_run(limit=4)
        A, B, C = runner.label_ablation.METHODS
        self.assertEqual(order, [A, B, C, A, C, B])
        self.assertEqual((normalizations, ocr_calls, calls, models), (2, 2, 4, 4))
        self.assertEqual(result['paired_A_C_ids'], ['N01', 'N02'])
        rows = json.loads((self.output() / 'predictions.json').read_text(encoding='utf-8'))
        for sid in ['N01', 'N02']:
            self.assertEqual(len({r['ocr_sha256'] for r in rows if r['id'] == sid}), 1)
            input_record = json.loads((self.output() / 'inputs' / (sid + '.json')).read_text(encoding='utf-8'))
            b = next(r for r in rows if r['id'] == sid and r['method'] == B)
            a = next(r for r in rows if r['id'] == sid and r['method'] == A)
            self.assertEqual(b['shared_preparation_charged_seconds'], input_record['image_preparation_seconds'])
            self.assertEqual(a['shared_preparation_charged_seconds'], input_record['shared_preparation_seconds'])

    def test_503_failure_is_preserved_without_retry(self):
        result, order, _, _, calls, _, _, _ = self.synthetic_run(
            limit=2, responses=[GeminiError(503, 'synthetic busy'), {'synthetic_response': True}])
        self.assertEqual(calls, 2)
        self.assertFalse(result['quota_stopped'])
        rows = json.loads((self.output() / 'predictions.json').read_text(encoding='utf-8'))
        failed = next(r for r in rows if r['method'] == runner.label_ablation.METHODS[1])
        self.assertEqual((failed['status'], failed['http_status'], failed['physical_calls']), ('error', 503, 1))
        self.assertNotIn('output', failed)

    def test_429_stops_further_model_calls_but_keeps_local_rules(self):
        second = copy.deepcopy(self.protocol['cases'][0]); second['id'] = 'N02'
        self.protocol['cases'].append(second); self.save_protocol()
        result, order, _, _, calls, models, _, _ = self.synthetic_run(limit=4, responses=GeminiError(429, 'quota'))
        self.assertEqual((calls, models, result['new_physical_calls']), (1, 1, 1))
        self.assertTrue(result['quota_stopped'])
        self.assertEqual(result['methods'][runner.label_ablation.METHODS[0]]['complete'], 2)

    def test_run_limit_is_not_exceeded_and_failures_consume_it(self):
        result, _, _, _, calls, models, _, _ = self.synthetic_run(limit=1, responses=GeminiError(None, 'network'))
        self.assertEqual((calls, models, result['new_physical_calls']), (1, 1, 1))
        self.assertEqual(result['methods'][runner.label_ablation.METHODS[2]]['statuses'], {'blocked_by_request_limit': 1})

    def test_shared_ledger_denial_stops_transport_boundary_without_counting_a_call(self):
        result, _, _, _, calls, models, _, _ = self.synthetic_run(limit=2, responses=BudgetError('existing UTC quota'))
        self.assertEqual((calls, models), (1, 1))
        self.assertEqual(result['new_physical_calls'], 0)
        self.assertTrue(result['budget_stopped'])

    def test_received_response_is_retained_when_parsing_fails(self):
        def invalid(method, response):
            raise ValueError('synthetic malformed schema')
        result, _, _, _, calls, _, _, _ = self.synthetic_run(limit=2, fake_model=invalid)
        self.assertEqual(calls, 2)
        rows = json.loads((self.output() / 'predictions.json').read_text(encoding='utf-8'))
        failed = [r for r in rows if r['status'] == 'error']
        self.assertEqual(len(failed), 2)
        self.assertTrue(all(r['raw_response'] == {'synthetic_response': True} for r in failed))
        self.assertTrue(all('output' not in r for r in failed))

    def test_invalid_call_limits_and_missing_authorization_are_rejected_before_work(self):
        for options in [{'max_new_calls': 17, 'allow_free_generation': True},
                        {'max_new_calls': 1},
                        {'max_new_calls': 1, 'allow_free_generation': True, 'prepare_only': True}]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                runner.run(self.protocol_path, self.output(), **options)
        self.assertFalse(self.output().exists())

    def test_unconfirmed_free_mode_prevents_ocr_or_provider_calls(self):
        with patch.object(runner, 'api_mode', return_value='cache'), \
             patch.object(runner, 'read_image') as ocr, \
             patch.object(runner.gemini, 'request_json') as transport:
            with self.assertRaisesRegex(ValueError, 'confirmed Free'):
                runner.run(self.protocol_path, self.output(), allow_free_generation=True, max_new_calls=1)
        ocr.assert_not_called(); transport.assert_not_called()


if __name__ == '__main__':
    unittest.main()
