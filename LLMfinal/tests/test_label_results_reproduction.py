"""Offline regression checks for the portable frozen/current saved-JSON replay."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import reproduce_label_results as replay


class LabelResultsReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.historical_hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                                 for path in (replay.DATA / 'protocol.json', replay.DATA / 'expected_results.json',
                                              replay.DATA / 'provenance.json')}
        cls.frozen = replay.reproduce()
        cls.current = replay.reproduce(version='current')

    def test_default_frozen_recomputes_original_rows_and_denominators(self):
        result = self.frozen
        self.assertEqual(result['reproduction_version'], 'frozen')
        self.assertEqual([result['methods'][name]['decision_correct'] for name in replay.METHODS], [28, 27, 30, 28])
        self.assertTrue(all(method['known_sugar_recalled'] == 3 and method['decision_total'] == 40
                            and method['cases'] == 8 for method in result['methods'].values()))
        self.assertEqual(result['original_transport_failures_included'][0]['http_status'], 503)

    def test_current_is_explicit_separate_and_preserves_original_files(self):
        result = self.current
        self.assertEqual(result['reproduction_version'], 'current')
        self.assertEqual([result['methods'][name]['decision_correct'] for name in replay.METHODS], [29, 29, 31, 29])
        self.assertTrue(all(method['known_sugar_recalled'] == 6 and method['unsupported_positive_decisions'] == 0
                            for method in result['methods'].values()))
        self.assertEqual(result['historical_expected_results'], self.frozen['historical_expected_results'])
        self.assertFalse(result['independent_human_gold'])
        self.assertTrue(result['all_eight_images_exposed_to_development'])
        self.assertTrue(all(result[key] == 0 for key in ('new_model_calls', 'new_ocr_engine_calls', 'images_read')))
        self.assertFalse(result['credentials_read'])
        for path, digest in self.historical_hashes.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

    def test_frozen_inference_does_not_use_current_parser(self):
        modules, metadata = replay.load_engine(replay.DATA, 'frozen')
        evidence = replay.read(replay.DATA / 'shared_ocr/NH005.json')
        profile = modules['personalization'].Profile(allergens=['우유'])
        with patch('eyes.ocr_rules.extract_ocr_observation', side_effect=AssertionError('Current parser was used')):
            result = replay.infer(modules, evidence, 'frozen-isolation', profile)
        self.assertEqual(result['source_mode'], 'label')
        self.assertEqual(metadata['ocr_rules_version'], 'ocr-rules-observation-v5.3')
        self.assertEqual(len(sys.modules[modules['ocr_rules'].__package__].__path__), 1)
        self.assertTrue(Path(modules['ocr_rules'].__file__).is_relative_to(replay.DATA / replay.FROZEN_ENGINE))

    def test_snapshot_source_tampering_fails_before_import(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            snapshot = folder / replay.FROZEN_ENGINE
            shutil.copytree(replay.DATA / replay.FROZEN_ENGINE, snapshot)
            path = snapshot / 'nutrition.py'
            path.write_bytes(path.read_bytes() + b'\n# changed\n')
            with self.assertRaisesRegex(ValueError, 'source hash mismatch'):
                replay.load_engine(folder, 'frozen')

    def test_missing_snapshot_dependency_never_falls_back_to_current(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            snapshot = folder / replay.FROZEN_ENGINE
            shutil.copytree(replay.DATA / replay.FROZEN_ENGINE, snapshot)
            (snapshot / 'nutrition.py').unlink()
            with self.assertRaises(FileNotFoundError):
                replay.load_engine(folder, 'frozen')

    def test_packager_candidates_include_every_snapshot_file_and_current_expected(self):
        needed = [*list((replay.DATA / replay.FROZEN_ENGINE).glob('*.py')),
                  replay.DATA / replay.FROZEN_ENGINE / 'manifest.json', replay.DATA / replay.CURRENT_EXPECTED]
        if (ROOT / 'scripts/prepare_llmfinal.py').is_file():
            from prepare_llmfinal import source_files
            files = source_files()
            for path in needed:
                self.assertIn(path.relative_to(ROOT).as_posix(), files)
        elif (ROOT / 'package_manifest.json').is_file():
            files = replay.read(ROOT / 'package_manifest.json')['files']
            for path in needed:
                relative = path.relative_to(ROOT).as_posix()
                self.assertIn(relative, files)
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), files[relative])
        else:
            self.skipTest('The internal packager and published manifest are absent in this source-only copy.')
        manifest = replay.read(replay.DATA / replay.FROZEN_ENGINE / 'manifest.json')
        self.assertEqual(len(manifest['files']), 9)

    def test_cli_never_overwrites_an_existing_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'old-report.json'
            original = b'{"preserve":true}\n'
            output.write_bytes(original)
            with patch.object(sys, 'argv', ['reproduce_label_results.py', '--output', str(output)]), \
                 patch.object(replay, 'reproduce', return_value={'status': 'passed'}):
                with self.assertRaises(FileExistsError):
                    replay.main()
            self.assertEqual(output.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
