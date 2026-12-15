"""Actual loopback HTTP checks on an isolated offline QA server, no new AI."""
import io
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]
import httpx
from PIL import Image
from eyes.runtime import build_fingerprint
from eyes.budget import summary
from validate_performance import distribution, cache_hashes
from verify_current_service import dump


def main():
    directory = (ROOT / sys.argv[1]).resolve()
    assert directory.is_relative_to((ROOT / 'experiments/performance_20261128').resolve())
    before = summary()['generation_attempts']
    before_cache = cache_hashes()
    qa = directory / 'http_qa'
    qa.mkdir(exist_ok=False)
    # Check availability, never reuse or stop another person's server.
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 8791))
    setup = """import sys
from pathlib import Path
sys.path.insert(0,'src')
from eyes import accounts,admin_store,gemini,baselines,pipeline
def deny(*a,**k):raise AssertionError('QA generation forbidden')
gemini.request_json=deny
baselines.request_json=deny
pipeline.generate_observation=deny
accounts.LOCAL=Path(sys.argv[1]);admin_store.LOCAL=Path(sys.argv[1])
import uvicorn
import app as application
@application.app.get('/qa/model-state')
def model_state():
 from eyes import ocr,front_latin,ingredient_rows
 return {'ocr_loaded':ocr._engine is not None,'english_loaded':front_latin._engine is not None,'korean_recognizer_loaded':ingredient_rows._recognizer is not None}
uvicorn.run(application.app,host='127.0.0.1',port=8791,log_level='warning')
"""
    env = {**os.environ, 'EYES_OFFLINE_DEMO': '1', 'PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK': 'True'}
    log = (qa / 'server.log').open('w', encoding='utf-8')
    server = subprocess.Popen([sys.executable, '-X', 'utf8', '-c', setup, str(qa / 'isolated_storage')],
                              cwd=ROOT, env=env, stdout=log, stderr=log,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    rows, errors, page_checks, retake_checks = [], [], [], []
    base = 'http://127.0.0.1:8791'
    profile = {'allergens': ['우유', '땅콩', '밀'], 'sugar_limit_g_per_100g': 10}
    blank = io.BytesIO()
    Image.new('RGB', (640, 480), (128, 128, 128)).save(blank, format='JPEG')
    dataset = json.loads((ROOT / 'experiments/front_auto_v2/dataset.json').read_text(encoding='utf-8'))
    cases = [('front_confirmed', (ROOT / next(x['path'] for x in dataset if x['split'] == 'development' and '복숭아' in x['name'])).read_bytes()),
             ('front_candidates', (ROOT / dataset[0]['path']).read_bytes()),
             ('label_cached_vlm', (ROOT / 'data/raw/official_pages/S005.png').read_bytes()),
             ('unreadable_frame', blank.getvalue())]
    if '--blank-first' in sys.argv[2:]:
        cases = cases[-1:] + cases[:-1]
    if '--include-brand' in sys.argv[2:]:
        brand_case=next(x for x in dataset if x['name']=='바나나라떼')
        cases.append(('brand_confirmed',(ROOT/brand_case['path']).read_bytes()))
    try:
        with httpx.Client(base_url=base, timeout=180) as client:
            for attempt in range(150):
                try:
                    health = client.get('/api/health').json()
                    break
                except (httpx.HTTPError, ValueError):
                    if server.poll() is not None:
                        raise RuntimeError('Own QA server exited; inspect QA log')
                    time.sleep(.2)
            else:
                raise RuntimeError('Own QA server startup timeout')
            assert health['build_id'] == build_fingerprint() and health['offline_demo']
            model_state_before = client.get('/qa/model-state').json()
            for route in ['/', '/shop', '/admin']:
                response = client.get(route)
                page_checks.append({'route': route, 'status': response.status_code})
                assert response.status_code == 200
            for name, data in cases:
                for repeat in range(1, 4):
                    headers = {'X-Eyes-Guest': uuid.uuid4().hex}
                    started = time.perf_counter()
                    response = client.post('/api/analyze', headers=headers,
                                           data={'profile': json.dumps(profile)},
                                           files={'image': ('public-image.jpg', data, 'image/jpeg')})
                    elapsed = time.perf_counter() - started
                    output = response.json()
                    aid = output.get('analysis_id')
                    ended = client.post('/api/guest/end', headers=headers)
                    released = client.get('/api/images/' + aid + '/0', headers=headers).status_code if aid else None
                    row = {'case': name, 'repeat': repeat, 'http_status': response.status_code,
                           'seconds': round(elapsed, 4), 'source_mode': output.get('source_mode'),
                           'product_name': output.get('product_name'), 'cache_hit': output.get('cache_hit'),
                           'identity_method': (output.get('catalog_lookup') or {}).get('method'),
                           'brand_proof': (output.get('catalog_lookup') or {}).get('identity_evidence',{}).get('brand_proof'),
                           'needs_additional_image': output.get('needs_additional_image'),
                           'candidate_count': len(output.get('front_candidates', [])),
                           'spoken_text_nonempty': bool(output.get('speech')),
                           'allergens': output.get('allergen_results'),
                           'guest_end_status': ended.status_code, 'image_after_end_status': released}
                    row['model_state_after'] = client.get('/qa/model-state').json()
                    rows.append(row)
                    dump(qa / 'responses.json', rows)
                    print(name + ' ' + str(repeat) + ': ' + str(response.status_code) + ' ' + str(round(elapsed, 3)) + 's', flush=True)
                    if response.status_code != 200 or not output.get('speech') or released != 404:
                        errors.append({'case': name, 'repeat': repeat, 'failure': 'response or guest release'})
                    decisions = {x['allergen']: x['decision'] for x in output.get('allergen_results', [])}
                    if name == 'front_confirmed' and (output.get('source_mode') != 'catalog' or decisions.get('우유') != 'CONTAINS'):
                        errors.append({'case': name, 'repeat': repeat, 'failure': 'expected DB confirmation and milk warning'})
                    if name == 'brand_confirmed' and (output.get('source_mode')!='catalog' or row['identity_method']!='front_ocr_enrolled_brand_name_quantity' or not row['brand_proof']):
                        errors.append({'case':name,'repeat':repeat,'failure':'brand, full product name and quantity must confirm together'})
                    if name == 'front_candidates' and (not output.get('front_candidates') or any(x != 'UNKNOWN' for x in decisions.values())):
                        errors.append({'case': name, 'repeat': repeat, 'failure': 'unconfirmed candidates must not supply allergy claims'})
                    if name == 'unreadable_frame' and (not output.get('needs_additional_image') or any(x != 'UNKNOWN' for x in decisions.values())):
                        errors.append({'case': name, 'repeat': repeat, 'failure': 'unreadable image must request another photo and abstain'})
                    if '--blank-first' in sys.argv[2:] and name == 'unreadable_frame' and any(row['model_state_after'].values()):
                        errors.append({'case': name, 'repeat': repeat, 'failure': 'blank frame unnecessarily loaded OCR'})
                    if name == 'label_cached_vlm' and output.get('source_mode') != 'label':
                        errors.append({'case': name, 'repeat': repeat, 'failure': 'expected actual label path'})
            if '--include-front-retake' in sys.argv[2:]:
                from eyes.imaging import prepare_image
                headers={'X-Eyes-Guest':uuid.uuid4().hex}
                first=client.post('/api/analyze',headers=headers,data={'profile':json.dumps(profile)},
                                  files={'image':('front.jpg',(ROOT/dataset[0]['path']).read_bytes(),'image/jpeg')})
                initial=first.json();assert first.status_code==200 and initial['source_mode']=='capture_request'
                current=(ROOT/dataset[7]['path']).read_bytes()
                second=client.post('/api/analyze',headers=headers,data={'profile':json.dumps(profile),'previous_id':initial['analysis_id']},
                                   files={'image':('retake.jpg',current,'image/jpeg')})
                answer=second.json();assert second.status_code==200
                image=client.get('/api/images/'+answer['analysis_id']+'/0',headers=headers)
                extra=client.get('/api/images/'+answer['analysis_id']+'/1',headers=headers)
                normalized,_=prepare_image(current)
                row={'requests':2,'first_status':first.status_code,'second_status':second.status_code,
                     'front_retake':answer.get('front_retake'),'images':len(answer.get('images',[])),
                     'correct_product':answer.get('product_name')=='바나나라떼',
                     'current_photo_displayed':image.status_code==200 and image.content==normalized,
                     'old_photo_excluded':extra.status_code==404,
                     'first_guidance':initial.get('capture_guidance')}
                retake_checks.append(row)
                if not (row['front_retake'] and row['images']==1 and row['correct_product'] and row['current_photo_displayed'] and row['old_photo_excluded']):
                    errors.append({'case':'front_retake','failure':'retake identity/photo alignment mismatch'})
                client.post('/api/guest/end',headers=headers)
            for name, fields, data in [('invalid_image', {'profile': json.dumps(profile)}, b'not-an-image'),
                                      ('invalid_profile', {'profile': '{invalid'}, blank.getvalue())]:
                response = client.post('/api/analyze', headers={'X-Eyes-Guest': uuid.uuid4().hex},
                                       data=fields, files={'image': ('image.jpg', data, 'image/jpeg')})
                page_checks.append({'case': name, 'status': response.status_code})
                if response.status_code not in {400, 413, 422}:
                    errors.append({'case': name, 'failure': 'bad input did not return client error'})
    finally:
        # Only this process, launched above, is stopped.
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)
        log.close()
    after = summary()['generation_attempts']
    result = {'passed': not errors and len(rows) == len(cases)*3, 'build_id': build_fingerprint(),
              'scenario_order': [name for name, _ in cases], 'model_state_before': model_state_before,
              'requests': len(rows)+sum(r['requests'] for r in retake_checks), 'front_retake_checks':retake_checks,'new_api_attempts': after - before,
              'cache_files_unchanged': before_cache == cache_hashes(),
              'latency': {name: distribution([r['seconds'] for r in rows if r['case'] == name]) for name, _ in cases},
              'responses': rows, 'page_and_invalid_input_checks': page_checks, 'errors': errors,
              'scope': 'Actual serial loopback HTTP, isolated account/admin DB, public photos and synthetic blank. '
                       'Frozen VLM reuse, existing OCR caches may be mixed; no physical camera, TTS listening or fresh cloud latency. '
                       'N=3 per scenario gives descriptive timing only. cache_hit on a response is not an OCR-cache guarantee.'}
    dump(directory / 'http_metrics.json', result)
    print(json.dumps({k: result[k] for k in ['passed', 'requests', 'new_api_attempts', 'cache_files_unchanged', 'latency', 'errors']}, ensure_ascii=False))
    assert result['passed'] and result['new_api_attempts'] == 0 and result['cache_files_unchanged']


if __name__ == '__main__':
    main()
