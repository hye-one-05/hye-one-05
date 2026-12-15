"""Exercise the offline child scorer on synthetic files in an isolated workspace."""
import hashlib,json,os,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class OfflineHumanRescoreTests(unittest.TestCase):
    def test_saved_references_required_and_all_three_methods_scored_without_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'src/eyes').mkdir(parents=True);(root/'scripts').mkdir()
            for source in (ROOT/'src/eyes').glob('*.py'):shutil.copyfile(source,root/'src/eyes'/source.name)
            for name in ['rescore_service_offline.py','verify_current_service.py','comparison_metrics.py','rescore_adjudicated.py','compare_latest.py']:
                shutil.copyfile(ROOT/'scripts'/name,root/'scripts'/name)
            def save(name,value):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
            sha='a'*64;sample={'id':'S001','image_sha256':sha}
            protocol={'samples':[sample],'methods':['VLM_ONLY','EVIDENCE_NO_DB','EYES_DB'],
                'profile':{'allergens':['우유','땅콩','밀'],'avoid_ingredients':[],'sugar_limit_g_per_100g':None,'explanation_length':'standard'}}
            save('data/manifests/service_verification_v1.json',protocol)
            save('experiments/service_verification/latest.json',{'directory':'experiments/service_verification/fixture'})
            save('experiments/service_verification/fixture/frozen_config.json',{'protocol':protocol})
            ref={'image_sha256':sha,'allergens':{'우유':'CONTAINS','땅콩':'UNKNOWN','밀':'UNKNOWN'},'sugar':{'value_g':None}}
            save('data/annotations/assistant_reference_adjudication_v4.json',{'rows':[{'id':'S001','views':{'full':ref}}]})
            predictions=root/'experiments/service_verification/fixture/predictions.jsonl'
            output={'allergen_results':[{'allergen':'우유','decision':'CONTAINS'}],'speech':'우유 함유 표시를 확인했습니다.'}
            predictions.write_text(''.join(json.dumps({'id':'S001','method':method,'status':'complete','output':output},ensure_ascii=False)+'\n' for method in protocol['methods']),encoding='utf-8')
            original_hash=hashlib.sha256(predictions.read_bytes()).hexdigest()
            env={k:v for k,v in os.environ.items() if k not in {'GEMINI_API_KEY','HACCP_API_KEY','PYTHONPATH'}}
            def run():
                result=subprocess.run([sys.executable,'-X','utf8',str(root/'scripts/rescore_service_offline.py')],cwd=root,env=env,capture_output=True,text=True,encoding='utf-8',timeout=30,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=='win32' else 0)
                self.assertEqual(result.returncode,0,result.stderr)
                return json.loads(result.stdout)
            missing=run();self.assertFalse(missing['completed']);self.assertEqual(missing['saved_products'],0)
            self.assertFalse((root/'experiments/service_verification/fixture/latest_scoring.json').exists())
            review={'id':'S001','revision':'b'*32,'image_sha256':sha,'reviewer_name':'synthetic fixture','prior_outputs_seen':True,'involved_in_development':True,
                'confirmed_directly':True,'allergens':[{'allergen':a,'decision':ref['allergens'][a],'quote':'우유 함유' if a=='우유' else ''} for a in ['우유','땅콩','밀']],
                'sugar':{'status':'UNKNOWN','value_g':None,'basis':None,'quote':''},'review_mode':'assisted','assistance_id':'c'*32,
                'assisted_checks':['우유','땅콩','밀','sugar'],'output_blind_self_reported':False,'independent_human_self_reported':False,
                'assistance_source':'synthetic_test_only','assistance_source_sha256':'d'*64}
            save('.local/verification/service_v1/S001/latest.json',review)
            scored=run();self.assertTrue(scored['completed']);self.assertEqual(scored['new_api_calls'],0);self.assertEqual(scored['assisted_reviews'],1)
            self.assertEqual(scored['primary']['paired_products'],1)
            for score in scored['primary']['methods'].values():self.assertEqual(score['decision_correct'],3);self.assertEqual(score['decision_total'],3)
            self.assertEqual(hashlib.sha256(predictions.read_bytes()).hexdigest(),original_hash)
            self.assertFalse((root/'.local/credentials').exists())
            self.assertEqual(len(list((root/'.local/verification/service_v1/scoring_snapshots').glob('*/human_references.json'))),1)

if __name__=='__main__':unittest.main()
