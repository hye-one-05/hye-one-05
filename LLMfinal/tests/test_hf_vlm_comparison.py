"""No inference: protect offline provenance, identical evidence and failure policy."""
import base64
import json
from pathlib import Path
import sys
import unittest
import tempfile
from unittest.mock import Mock, patch
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'src')]
from compare_hf_vlm import checked_url, request_body, response_text, reprocess, MemoryProbe
from eyes.personalization import Profile
from eyes.schemas import ProductObservation
from run_local_vlm_server import stop_owned
import run_awake_comparison as awake


def unknown():
    field={'status':'not_visible','value':None,'evidence_text':None}
    return {'product_name':dict(field),'net_quantity':dict(field),'ingredients':dict(field),
            'allergen_label_status':'not_visible','allergen_declarations':[], 'ingredient_mentions':[],
            'sugar':{'status':'not_visible','value_g':None,'basis':None,'evidence_text':None},
            'needs_additional_image':True,'requested_region':'원재료·알레르기 표시'}


class HfComparisonTests(unittest.TestCase):
    def test_only_explicit_loopback_origins(self):
        for url in ['https://127.0.0.1:8865','http://example.com:80','http://127.0.0.1',
                    'http://user@127.0.0.1:8865','http://127.0.0.1:8865/path',
                    'http://127.0.0.1:8865?key=private','http://127.0.0.1:8865#fragment']:
            with self.assertRaises(ValueError,msg=url):checked_url(url)
        for url in ['http://127.0.0.1:8865','http://localhost:8865/','http://[::1]:8865']:
            self.assertEqual(checked_url(url),url.rstrip('/'))

    def test_request_keeps_prepared_image_bytes_and_common_schema(self):
        data=b'synthetic-jpeg-bytes'
        body=request_body(data,{'engine':'synthetic','lines':[]},'local-model')
        image=body['messages'][1]['content'][2]['image_url']['url']
        self.assertEqual(base64.b64decode(image.split(',',1)[1]),data)
        self.assertEqual(body['response_format']['json_schema']['schema'],ProductObservation.model_json_schema())
        self.assertEqual(body['temperature'],0)
        self.assertEqual(body['max_tokens'],4096)

    def test_reference_and_model_triggered_ocr_are_not_in_the_request(self):
        ocr={'engine':'synthetic','lines':[{'id':'a','text':'원재료명','confidence':.99},
             {'id':'b','text':'IDENTITY_ONLY','identity_only':True}],
             'detail_lines':[{'id':'detail','text':'DO_NOT_SHARE_DETAIL'}]}
        body=request_body(b'image',ocr,'local-model')
        prompt=json.dumps(body,ensure_ascii=False)
        self.assertIn('a: 원재료명',prompt)
        for value in ['IDENTITY_ONLY','DO_NOT_SHARE_DETAIL','allergen_scoreable','independent_human_gold']:
            self.assertNotIn(value,prompt)

    def test_explicit_adapter_only_adds_format_instructions(self):
        ocr={'engine':'synthetic','lines':[{'id':'x','text':'읽은 원문','confidence':1}]}
        native=request_body(b'image',ocr,'local-model','qwen-vl')
        explicit=request_body(b'image',ocr,'local-model','qwen-vl',True)
        self.assertEqual(native['messages'][1],explicit['messages'][1])
        self.assertEqual(native['response_format'],explicit['response_format'])
        self.assertTrue(explicit['messages'][0]['content'].startswith(native['messages'][0]['content']))
        self.assertIn('status=visible',explicit['messages'][0]['content'])
        self.assertIn('셋 모두 null',explicit['messages'][0]['content'])
        for field in ['independent_human_gold','allergen_scoreable','reference_sha256']:
            self.assertNotIn(field,explicit['messages'][0]['content'])

    def test_qwen_sampling_is_explicit_and_unknown_mode_is_rejected(self):
        body=request_body(b'image',{'engine':'synthetic','lines':[]},'local-model','qwen-vl')
        self.assertEqual({key:body[key] for key in ['temperature','top_p','top_k','min_p','presence_penalty','repeat_penalty']},
                         {'temperature':.7,'top_p':.8,'top_k':20,'min_p':0,'presence_penalty':1.5,'repeat_penalty':1.0})
        with self.assertRaises(ValueError):
            request_body(b'image',{'engine':'synthetic','lines':[]},'local-model','unknown')

    def test_truncated_and_missing_responses_are_errors(self):
        for response in [{},{'choices':[]},{'choices':[{'finish_reason':'length','message':{'content':'{}'}}]},
                         {'choices':[{'finish_reason':'stop','message':{'content':None}}]}]:
            with self.assertRaises(ValueError):response_text(response)
        self.assertEqual(response_text({'choices':[{'finish_reason':'stop','message':{'content':'{}'}}]}),'{}')

    def test_unknown_stays_unknown_without_safety_guarantee(self):
        reference={'allergens':{'우유':'UNKNOWN'},'sugar':{'value_g':None}}
        result=reprocess(json.dumps(unknown(),ensure_ascii=False),{'engine':'synthetic','lines':[]},
                         'synthetic',Profile(allergens=['우유']),reference)
        self.assertTrue(result['strict_schema_valid'])
        self.assertEqual(result['output']['allergen_results'][0]['decision'],'UNKNOWN')
        self.assertEqual(result['score']['decision_correct'],1)
        self.assertNotIn('안전합니다',result['output']['speech'])

    def test_unsupported_model_declaration_is_blocked_by_the_shared_guard(self):
        observation=unknown();observation['allergen_label_status']='partly_readable'
        observation['allergen_declarations']=[{'allergen':'우유','kind':'CONTAINS','evidence_text':'우유 함유'}]
        reference={'allergens':{'우유':'UNKNOWN'},'sugar':{'value_g':None}}
        result=reprocess(json.dumps(observation,ensure_ascii=False),{'engine':'synthetic','lines':[]},
                         'synthetic',Profile(allergens=['우유']),reference)
        self.assertEqual(result['output']['allergen_results'][0]['decision'],'UNKNOWN')
        self.assertEqual(result['score']['unsupported_positive_decisions'],0)
        self.assertGreater(result['evidence_diagnostics']['unsupported_candidate_fields'],0)

    def test_optional_memory_probe_does_not_touch_other_processes(self):
        with MemoryProbe(None) as probe:self.assertIsNone(probe.thread)
        self.assertEqual(probe.peak,0)

    def test_disappeared_model_pid_is_an_unknown_measurement(self):
        with patch('psutil.Process',side_effect=psutil.NoSuchProcess(2147483647)):
            with MemoryProbe(2147483647) as probe:pass
        self.assertEqual(probe.error,'NoSuchProcess')
        self.assertEqual(probe.peak,0)

    def test_stop_refuses_a_reused_pid_without_terminating_it(self):
        process=Mock();process.create_time.return_value=200
        with patch('psutil.Process',return_value=process):
            with self.assertRaisesRegex(ValueError,'reused'):
                stop_owned({'pid':7,'process_create_time':100})
        process.terminate.assert_not_called()

    def test_stop_refuses_a_different_executable_without_terminating_it(self):
        process=Mock();process.create_time.return_value=100;process.exe.return_value=str(ROOT/'different.exe')
        with patch('psutil.Process',return_value=process):
            with self.assertRaisesRegex(ValueError,'Executable mismatch'):
                stop_owned({'pid':7,'process_create_time':100,'executable':str(ROOT/'expected.exe')})
        process.terminate.assert_not_called()

    def test_stop_only_terminates_the_exact_owned_command(self):
        expected=str(ROOT/'expected.exe');process=Mock()
        process.create_time.return_value=100;process.exe.return_value=expected
        process.cmdline.return_value=[expected,'--port','8865']
        record={'pid':7,'process_create_time':100,'executable':expected,'argv':[expected,'--port','8865']}
        with patch('psutil.Process',return_value=process):self.assertTrue(stop_owned(record))
        process.terminate.assert_called_once();process.kill.assert_not_called()

    def test_idle_sleep_request_is_released_when_comparison_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);out=root/'experiments/failure-case'
            kernel=Mock();kernel.SetThreadExecutionState.return_value=1
            def fail(*args,**kwargs):
                out.mkdir(parents=True)
                raise RuntimeError('synthetic comparison failure')
            with patch.object(awake,'ROOT',root),patch.object(awake.os,'name','nt'),\
                    patch.object(awake.ctypes,'windll',Mock(kernel32=kernel)),\
                    patch.object(awake.sys,'argv',['wrapper','--','--output','experiments/failure-case']),\
                    patch.object(awake.runpy,'run_path',side_effect=fail):
                with self.assertRaisesRegex(RuntimeError,'synthetic comparison failure'):
                    awake.main()
            self.assertEqual([call.args[0] for call in kernel.SetThreadExecutionState.call_args_list],
                             [0x80000001,0x80000000])
            record=json.loads((out/'idle_sleep_guard.json').read_text(encoding='utf-8'))
            self.assertTrue(record['idle_sleep_request_released'])
            self.assertFalse(record['power_plan_changed'])


if __name__=='__main__':unittest.main()
