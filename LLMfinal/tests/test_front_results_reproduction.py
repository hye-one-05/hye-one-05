"""Portable source-paired basic OCR replay; no new image inference or user DB."""
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import reproduce_front_results as replay


class FrontResultsReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = replay.reproduce()

    def test_same_saved_basic_ocr_reproduces_paired_candidate_results(self):
        result = self.result
        self.assertEqual(result['methods'], {'before': {'included': 30, 'correct_auto': 1, 'wrong_auto': 0},
                                            'after': {'included': 33, 'correct_auto': 1, 'wrong_auto': 0}})
        self.assertEqual(result['cases'], 60)
        self.assertEqual(result['catalog_products'], 605)
        self.assertEqual(result['quick_eligible'], 9)
        self.assertEqual(result['inactive_product_ids'], [])
        self.assertFalse(result['local_admin_or_reviewed_catalog_read'])
        self.assertFalse(result['independent_human_reviewed'])
        self.assertTrue(result['all_cases_exposed_to_development'])
        self.assertTrue(result['source_pairing_is_not_image_visible_ground_truth'])
        self.assertTrue(all(result[key] == 0 for key in ('new_ocr_calls', 'new_model_api_calls', 'new_network_calls', 'images_read')))

    def test_public_product_loader_reads_only_two_public_catalogs(self):
        records = [[{'id': 'public-a', 'reviewed': True}], [{'id': 'public-b', 'reviewed': True}]]
        model = SimpleNamespace(Product=SimpleNamespace(model_validate=lambda record: SimpleNamespace(id=record['id'])))
        with patch.object(replay, 'read', side_effect=records) as reader:
            products = replay.public_products(model, set())
        self.assertEqual([product.id for product in products], ['public-a', 'public-b'])
        self.assertEqual([call.args[0] for call in reader.call_args_list],
                         [ROOT / 'data/products/catalog.json', ROOT / 'data/products/haccp_verified.json'])

    def test_changed_exported_ocr_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / 'front'
            shutil.copytree(replay.DATA, folder)
            (folder / 'observations.json').write_bytes(b'{"cases":[]}\n')
            with self.assertRaisesRegex(ValueError, 'Export hash mismatch'):
                replay.verify_inputs(folder)

    def test_changed_current_lookup_dependency_is_rejected(self):
        original = replay.sha
        target = ROOT / 'src/eyes/front_lookup.py'
        with patch.object(replay, 'sha', side_effect=lambda path: '0' * 64 if path == target else original(path)):
            with self.assertRaisesRegex(ValueError, 'Current lookup source hash mismatch'):
                replay.verify_inputs(replay.DATA)

    def test_snapshot_and_inputs_are_present_in_packager_or_published_manifest(self):
        needed = [path for path in replay.DATA.rglob('*') if path.is_file() and '__pycache__' not in path.parts]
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

    def test_output_report_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'old.json'
            original = b'{"preserved":true}\n'
            output.write_bytes(original)
            with patch.object(sys, 'argv', ['reproduce_front_results.py', '--output', str(output)]), \
                 patch.object(replay, 'reproduce', return_value={'status': 'passed'}):
                with self.assertRaises(FileExistsError):
                    replay.main()
            self.assertEqual(output.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
