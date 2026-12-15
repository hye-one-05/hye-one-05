"""Protect comparison provenance and the separate pre-change implementation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'scripts'),
                str(Path(__file__).resolve().parents[1] / 'src')]
import compare_label_precision as replay


class PrecisionComparisonTests(unittest.TestCase):
    def test_historical_claims_do_not_replace_the_baseline_implementation(self):
        config = {'reference_path': 'fixture_reference.json', 'reference_sha256': 'fixture',
                  'profile': {'allergens': ['우유']},
                  'cases': [{'id': 'FIXTURE', 'cache_path': 'fixture_cache.json', 'cache_sha256': 'fixture'}]}
        references = {'rows': [{'id': 'FIXTURE', 'allergens': {'우유': 'UNKNOWN'}}]}
        historical = {'rows': [{'id': 'FIXTURE', 'variant': 'after', 'claims': {'우유': 'UNKNOWN'}}],
                      'summary': {'after': {'correct': 1, 'total': 1}}}
        fact = {'ocr': {'engine': 'fixture', 'lines': []}}
        inputs = Mock()
        inputs.read.side_effect = [config, references, historical, fact]
        implementation = object()
        output = {'allergen_results': [{'allergen': '우유', 'decision': 'UNKNOWN'}]}
        with patch.object(replay, 'sha', return_value='fixture'), \
             patch.object(replay, 'infer', return_value=output) as infer, \
             patch.object(replay, 'score_alternatives', return_value={}), \
             patch.object(replay, 'metric_tables', return_value={}):
            rows, _ = replay.replay_ten(inputs, implementation)
        baseline_calls = [call for call in infer.call_args_list if 'baseline' in call.kwargs]
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(baseline_calls), 2)
        self.assertTrue(all(call.kwargs['baseline'] is implementation for call in baseline_calls))

    def test_input_hash_guard_detects_mutation_after_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fixture.json'
            path.write_text(json.dumps({'fixture': 1}), encoding='utf-8')
            inputs = replay.Inputs()
            self.assertEqual(inputs.read(path), {'fixture': 1})
            path.write_text(json.dumps({'fixture': 2}), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'input changed'):
                inputs.unchanged()


if __name__ == '__main__':
    unittest.main()
