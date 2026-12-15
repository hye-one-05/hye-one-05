from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from app import app
from eyes import budget
from eyes.metrics import aggregate,score_output


class PublicApiTests(unittest.TestCase):
    def setUp(self):
        admin_folder=tempfile.TemporaryDirectory()
        self.addCleanup(admin_folder.cleanup)
        admin_local=patch('eyes.admin_store.LOCAL',Path(admin_folder.name))
        admin_local.start()
        self.addCleanup(admin_local.stop)
        self.client=TestClient(app)

    def test_catalog_exposes_only_development_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.png';source.write_bytes(b'fixture')
            base={'name':'개발예시','source_type':'official_page_capture','source_url':'https://example.com',
                  'image_path':str(source),'partial_image_path':str(source),'visible_reference':{'contains_text':'private reference'}}
            rows=[{**base,'id':'DEV','split':'development'}, {**base,'id':'HELD','split':'evaluation'},
                  {**base,'id':'MISSING','split':'development','image_path':'missing.png'}]
            with patch('app.catalog',return_value=rows):response=self.client.get('/api/samples')
        self.assertEqual(response.status_code,200)
        self.assertEqual([row['id'] for row in response.json() if not row.get('replay_mode')],['DEV'])
        self.assertNotIn('visible_reference',response.text)
        self.assertNotIn('contains_text',response.text)

    def test_heldout_sample_not_in_public_demo(self):
        self.assertEqual(self.client.get('/api/samples/S005/image').status_code,404)
        self.assertEqual(self.client.get('/api/samples/L004/image').status_code,404)

    def test_invalid_image_rejected_without_model_call(self):
        response=self.client.post('/api/analyze',files={'image':('a.jpg',b'not an image','image/jpeg')},data={'profile':'{"allergens":["우유"]}'})
        self.assertEqual(response.status_code,400)

    def test_cross_site_post_blocked(self):
        response=self.client.post('/api/rephrase',headers={'Origin':'https://example.org'},json={})
        self.assertEqual(response.status_code,403)


class MetricAndBudgetTests(unittest.TestCase):
    def test_empty_claim_denominator_is_na(self):
        result=aggregate([])
        self.assertIsNone(result['structured_claim_error_rate'])

    def test_false_absence_against_unseen_reference_is_error(self):
        output={'allergen_results':[{'allergen':'우유','decision':'NOT_DECLARED_IN_READ_LABEL'}],'speech':'우유 표시가 없습니다.'}
        result=score_output(output,{'allergens':{'contains':None}},{'allergens':['우유']})
        self.assertEqual(result['unsupported_structured_claims'],1)
        self.assertEqual(result['decision_correct'],0)

    def test_timeout_keeps_reservation(self):
        previous=budget.LOCAL
        with tempfile.TemporaryDirectory() as folder:
            try:
                budget.LOCAL=Path(folder)
                ticket=budget.reserve();budget.settle(ticket,None)
                self.assertEqual(budget.summary()['reserved_krw'],100)
            finally:budget.LOCAL=previous

    def test_limit_applies_before_request(self):
        previous=budget.LOCAL
        with tempfile.TemporaryDirectory() as folder:
            try:
                budget.LOCAL=Path(folder)
                with budget.database() as db:
                    db.execute("INSERT INTO requests VALUES ('near-limit','test','complete',0,7900,0,0)")
                    db.commit()
                with self.assertRaises(budget.BudgetError):budget.reserve()
            finally:budget.LOCAL=previous


if __name__=='__main__':unittest.main()
