"""Check a manifest-listed submission in a disposable, loopback-only checkout.

Uses this Python interpreter's installed core dependencies. It does not install
dependencies, access an existing server, or copy the user's runtime/database.
"""
import argparse
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_SAMPLES = {'replay-l002', 'replay-s001', 'replay-nacho-db'}
METHOD_RESULTS = {'A_SHARED': 28, 'B_LOCAL_CROPS': 27, 'C_IMAGE_REGIONS': 30, 'D_TEXT_REGIONS': 28}
CURRENT_METHOD_RESULTS = {'A_SHARED': 29, 'B_LOCAL_CROPS': 29, 'C_IMAGE_REGIONS': 31, 'D_TEXT_REGIONS': 29}


class CheckFailure(RuntimeError):
    pass


def require(condition, code):
    if not condition:
        raise CheckFailure(code)


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def verify_manifest(project):
    manifest_path = project / 'package_manifest.json'
    manifest = read(manifest_path)
    files = manifest.get('files')
    require(isinstance(files, dict) and bool(files), 'manifest_files_missing')
    banned_parts = {'.local', '.venv', 'venv', '__pycache__', '.git', '.gradle', '.kotlin'}
    banned_suffixes = {'.sqlite', '.sqlite3', '.db', '.db3', '.pem', '.key', '.jks', '.keystore',
                       '.gguf', '.safetensors', '.pdiparams', '.onnx', '.pt', '.pth', '.pyc', '.pyo'}
    key_marker = re.compile(rb'AIza[0-9A-Za-z_-]{30,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')
    for relative, expected in files.items():
        require(isinstance(relative, str) and '\\' not in relative and ':' not in relative,
                'manifest_path_not_portable')
        parts = PurePosixPath(relative).parts
        require(parts and not relative.startswith('/') and all(part not in {'.', '..'} for part in parts),
                'manifest_path_unsafe')
        require(PurePosixPath(relative).as_posix() == relative, 'manifest_path_not_canonical')
        lower = [part.casefold() for part in parts]
        require(not banned_parts.intersection(lower), 'private_runtime_listed')
        require(not any(lower[index:index + 2] in [['data', 'private'], ['data', 'raw'],
                                                   ['references', 'originals']]
                        for index in range(len(lower) - 1)), 'private_or_original_data_listed')
        name = lower[-1]
        require(not (name == '.env' or name.startswith('.env.') and name != '.env.example'), 'environment_secret_listed')
        require(name != 'runtime_policy.json' and not name.endswith(('.sqlite-wal', '.sqlite-shm', '.db-wal', '.db-shm')),
                'local_policy_or_database_sidecar_listed')
        require(Path(name).suffix not in banned_suffixes, 'database_key_or_model_listed')
        require(isinstance(expected, str) and re.fullmatch(r'[0-9a-fA-F]{64}', expected), 'manifest_hash_invalid')
        path = project.joinpath(*parts)
        require(path.resolve().is_relative_to(project) and path.is_file() and not path.is_symlink(),
                'manifest_file_missing_or_unsafe')
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == expected.lower(), 'manifest_hash_mismatch')
        require(not key_marker.search(raw), 'plaintext_key_marker_found')
    needed = {'app.py', 'scripts/reproduce_label_results.py', 'src/eyes/public_demo.py',
              'data/products/catalog.json', 'data/products/haccp_verified.json'}
    needed.update('data/public_demo/' + sample + '.json' for sample in PUBLIC_SAMPLES)
    require(needed.issubset(files), 'required_submission_file_missing')
    return manifest, files


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


class LocalClient:
    def __init__(self, base, guest=None):
        self.base = base
        self.guest = guest
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(self, path, body=None, method=None, expected=200, binary=False):
        require(path.startswith('/api/') and '://' not in path, 'nonlocal_request_rejected')
        headers = {'Content-Type': 'application/json'}
        if self.guest:
            headers['X-Eyes-Guest'] = self.guest
        payload = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
        request = urllib.request.Request(self.base + path, data=payload, headers=headers,
                                         method=method or ('POST' if body is not None else 'GET'))
        try:
            with self.opener.open(request, timeout=12) as response:
                status, raw, response_headers = response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            status, raw, response_headers = error.code, error.read(), error.headers
        require(status == expected, 'unexpected_http_status_' + str(expected) + '_' + str(status))
        if binary:
            return raw, response_headers
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError):
            raise CheckFailure('api_response_not_json') from None


def check_replay_schema(result):
    require(result.get('replay_mode') is True and result.get('execution_mode') == 'stored_result_replay',
            'stored_replay_marker_missing')
    require(result.get('new_ocr_inference') is False and result.get('new_model_inference') is False,
            'replay_claims_new_inference')
    require(result.get('source_mode') == 'stored_replay' and result.get('model') == 'stored-result-replay',
            'replay_source_mode_ambiguous')
    require(bool(result.get('replay_note')) and '실제 상품 사진이 아닙니다' in result['replay_note'],
            'card_explanation_missing')
    require(bool(result.get('images')) and all(image.get('replay_preview') is True for image in result['images']),
            'replay_preview_marker_missing')
    for entry in result.get('evidence', []):
        require(entry.get('evidence_origin') in {'stored_catalog', 'stored_ocr'}
                and entry.get('image_id') is None and entry.get('lines') == [], 'card_used_as_ocr_evidence')


def check_card(raw, headers):
    require(headers.get_content_type() == 'image/svg+xml', 'replay_card_media_type_invalid')
    text = raw.decode('utf-8')
    require('<svg' in text and '실제 상품 사진이 아닙니다' in text, 'replay_card_notice_missing')
    require('<image' not in text.casefold() and '<script' not in text.casefold()
            and 'data:image' not in text.casefold(), 'replay_card_embeds_original_image')


def check_api(base, checks):
    guest = LocalClient(base, secrets.token_hex(16))
    other = LocalClient(base, secrets.token_hex(16))
    health = guest.request('/api/health')
    require(health.get('status') == 'ok' and health.get('privacy_mode') == 'guest_memory_only_v1', 'health_privacy_invalid')
    require(health.get('offline_demo') is True and health.get('api_mode') == 'cache'
            and health.get('external_ai_enabled') is False and health.get('paid_api_enabled') is False,
            'offline_policy_invalid')
    require(health.get('catalog_products') == 605 and health.get('product_lookup') == 'local_catalog_first',
            'catalog_count_not_605')
    products = guest.request('/api/products')
    require(len(products) == 605 and all(row.get('source', {}).get('url') for row in products), 'catalog_sources_missing')
    budget_before = health['budget']
    require(budget_before['free_generation_attempts'] == 0 and budget_before['free_calls_today_utc'] == 0,
            'temporary_generation_ledger_not_empty')
    checks['health_privacy_offline_catalog_605'] = True

    samples = guest.request('/api/samples')
    require({row['id'] for row in samples} == PUBLIC_SAMPLES
            and all(row.get('replay_mode') is True for row in samples), 'three_public_replays_missing')
    profile_a = {'allergens': ['우유'], 'avoid_ingredients': [], 'sugar_limit_g_per_100g': 1}
    profile_b = {'allergens': ['새우'], 'avoid_ingredients': [], 'sugar_limit_g_per_100g': 10}
    results = {}
    request_ids = {}
    for sample in sorted(PUBLIC_SAMPLES):
        request_ids[sample] = secrets.token_hex(16)
        result = guest.request('/api/analyze-sample', {'sample_id': sample, 'view': 'full',
                                 'profile': profile_a, 'request_id': request_ids[sample]})
        check_replay_schema(result)
        processing=result.get('vlm_processing',{})
        require(processing.get('status')=='stored_replay', 'stored_vlm_provenance_missing')
        require(sample!='replay-nacho-db' or not processing.get('roles'), 'database_replay_claimed_vlm')
        check_card(*guest.request('/api/samples/' + sample + '/image?view=full', binary=True))
        check_card(*guest.request('/api/images/' + result['analysis_id'] + '/0', binary=True))
        results[sample] = result
    checks['three_replays_and_explicit_nonphoto_cards'] = True

    initial = results['replay-l002']
    changed = guest.request('/api/rephrase', {'analysis_id': initial['analysis_id'], 'profile': profile_b})
    check_replay_schema(changed)
    require(changed.get('vlm_processing',{}).get('status')=='stored_replay', 'rephrase_claimed_fresh_vlm')
    require(initial['sugar_comparison']['decision'] == 'EXCEEDS_LIMIT'
            and changed['sugar_comparison']['decision'] == 'WITHIN_LIMIT', 'profile_sugar_decision_did_not_change')
    require(abs(initial['sugar_comparison']['value_g_per_100g'] - 4.8) < .0001
            and abs(changed['sugar_comparison']['value_g_per_100g'] - 4.8) < .0001, 'stored_sugar_value_not_recomputed')
    require({row['allergen'] for row in initial['allergen_results']} == {'우유'}
            and {row['allergen'] for row in changed['allergen_results']} == {'새우'}
            and initial['speech'] != changed['speech'], 'profile_allergen_or_speech_did_not_change')
    unknown = guest.request('/api/rephrase', {'analysis_id': results['replay-s001']['analysis_id'],
                            'profile': {'allergens': ['땅콩'], 'sugar_limit_g_per_100g': 5}})
    require(unknown['allergen_results'][0]['decision'] == 'UNKNOWN'
            and unknown['sugar_comparison']['decision'] == 'UNKNOWN'
            and '무함유' not in unknown['speech'], 'unknown_changed_to_absence')
    checks['actual_profile_difference_and_unknown_preserved'] = True

    analysis_id = initial['analysis_id']
    other.request('/api/rephrase', {'analysis_id': analysis_id, 'profile': profile_a}, expected=404)
    other.request('/api/images/' + analysis_id + '/0', expected=404)
    other.request('/api/analysis-progress/' + request_ids['replay-l002'], expected=404)
    require(guest.request('/api/analysis-progress/' + request_ids['replay-l002'])['state'] == 'complete',
            'guest_progress_missing')
    require(guest.request('/api/guest/end', {})['ended'] is True, 'guest_end_failed')
    guest.request('/api/rephrase', {'analysis_id': analysis_id, 'profile': profile_a}, expected=404)
    guest.request('/api/images/' + analysis_id + '/0', expected=404)
    guest.request('/api/analyze-sample', {'sample_id': 'replay-l002', 'profile': profile_a}, expected=410)
    checks['guest_owner_and_end_isolation'] = True

    member = LocalClient(base)
    stranger = LocalClient(base)
    require(stranger.request('/api/account/me')['user'] is None, 'fresh_cookie_has_account')
    username, password = 'check_' + secrets.token_hex(6), secrets.token_urlsafe(24)
    preferences = {**profile_a, 'auto_voice': False, 'profile_configured': True}
    registered = member.request('/api/account/register', {'username': username, 'password': password,
                                  'display_name': '재현 검사', 'preferences': preferences})['user']
    require(bool(registered.get('id')) and member.request('/api/account/me')['user']['id'] == registered['id'],
            'registration_session_missing')
    require(stranger.request('/api/account/me')['user'] is None, 'account_cookie_not_isolated')
    preferences = {**profile_b, 'auto_voice': True, 'profile_configured': True}
    updated = member.request('/api/account/profile', {'account_id': registered['id'], 'display_name': '검사 프로필',
                                'preferences': preferences}, method='PUT')['user']
    require(updated['preferences']['allergens'] == ['새우'] and updated['preferences']['sugar_limit_g_per_100g'] == 10,
            'account_profile_not_saved')
    member.request('/api/account/logout', {})
    require(member.request('/api/account/me')['user'] is None, 'account_logout_failed')
    logged_in = stranger.request('/api/account/login', {'username': username, 'password': password})['user']
    require(logged_in['id'] == registered['id'] and logged_in['preferences'] == updated['preferences']
            and stranger.request('/api/account/me')['user']['preferences'] == updated['preferences'],
            'account_profile_not_restored')
    stranger.request('/api/account/logout', {})
    checks['temporary_account_register_login_profile_restore'] = True

    after = other.request('/api/health')
    for key in ('generation_attempts', 'free_generation_attempts', 'free_calls_today_utc'):
        require(after['budget'][key] == budget_before[key], 'external_generation_ledger_changed')
    require(after['external_ai_enabled'] is False and after['paid_api_enabled'] is False, 'external_ai_became_enabled')
    checks['external_generation_ledger_unchanged'] = True


def stop(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def expected_build(checkout):
    paths = [checkout / 'app.py']
    for directory in ('src/eyes', 'web', 'prompts', 'data/products'):
        paths.extend(path for path in (checkout / directory).rglob('*') if path.is_file()
                     and path.suffix in {'.py', '.js', '.css', '.html', '.json', '.txt'})
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(checkout).as_posix().encode())
        digest.update(b'\0')
        digest.update(path.read_bytes())
    return digest.hexdigest()[:24]


def run(project):
    report = {'status': 'failed', 'scope': 'Disposable manifest-listed checkout on this PC; installed interpreter dependencies reused. No clean reinstall or physical-device validation.',
              'python_version': sys.version.split()[0], 'checks': {}, 'external_model_calls': None,
              'credentials_copied': False, 'personal_database_copied': False,
              'temporary_server_stopped': False, 'temporary_checkout_removed': False}
    checks = report['checks']
    process = None
    temporary = None
    log = None
    try:
        _, files = verify_manifest(project)
        checks['manifest_paths_hashes_and_private_exclusions'] = True
        report['manifest_file_count'] = len(files)
        temporary = tempfile.TemporaryDirectory(prefix='eyes-submission-check-')
        checkout = Path(temporary.name).resolve()
        require(checkout.parent == Path(tempfile.gettempdir()).resolve()
                and checkout.name.startswith('eyes-submission-check-'), 'temporary_path_unsafe')
        for relative in files:
            target = checkout / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(project / relative, target)
        shutil.copy2(project / 'package_manifest.json', checkout / 'package_manifest.json')
        require(not (checkout / '.local').exists() and not (checkout / '.venv').exists(), 'runtime_copied_to_check')
        build = expected_build(checkout)
        env = {**os.environ, 'EYES_OFFLINE_DEMO': '1', 'PYTHONIOENCODING': 'utf-8',
               'PYTHONDONTWRITEBYTECODE': '1', 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
               'PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK': 'True'}
        for name in ('GEMINI_API_KEY', 'HACCP_API_KEY', 'GOOGLE_API_KEY', 'GOOGLE_APPLICATION_CREDENTIALS',
                     'PYTHONPATH', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
            env.pop(name, None)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        base = 'http://127.0.0.1:' + str(port)
        log = (checkout / 'isolated_server.log').open('wb')
        process = subprocess.Popen([sys.executable, '-B', '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1',
                                    '--port', str(port), '--no-access-log'], cwd=checkout, env=env,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        client = LocalClient(base)
        deadline = time.monotonic() + 45
        while True:
            require(process.poll() is None, 'isolated_server_start_failed')
            try:
                health = client.request('/api/health')
                if health.get('status') == 'ok':
                    require(health.get('build_id') == build, 'isolated_server_build_mismatch')
                    break
            except (OSError, ValueError):
                pass
            require(time.monotonic() < deadline, 'isolated_server_start_timeout')
            time.sleep(.15)
        check_api(base, checks)
        report['external_model_calls'] = 0
        for version, expected, sugar, key in [('frozen', METHOD_RESULTS, 3, 'label_results'),
                                               ('current', CURRENT_METHOD_RESULTS, 6, 'current_label_results')]:
            completed = subprocess.run([sys.executable, '-B', 'scripts/reproduce_label_results.py', '--version', version], cwd=checkout,
                                       env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            require(completed.returncode == 0, 'label_json_replay_failed_' + version)
            label = json.loads(completed.stdout.decode('utf-8'))
            require(label.get('status') == 'passed' and label.get('reproduction_version') == version
                    and label.get('new_model_calls') == 0 and label.get('new_ocr_engine_calls') == 0
                    and label.get('images_read') == 0, 'label_replay_scope_invalid')
            report[key] = {}
            for method, correct in expected.items():
                result = label['methods'][method]
                require(result['decision_correct'] == correct and result['decision_total'] == 40
                        and result['known_sugar_recalled'] == sugar and result['known_sugar_total'] == 8,
                        'label_replay_metrics_changed_' + version)
                report[key][method] = {'allergy_correct': correct, 'allergy_total': 40,
                                      'sugar_correct': sugar, 'sugar_total': 8}
        checks['saved_json_metrics_recomputed'] = True
        checks['current_json_metrics_recomputed'] = True
        completed = subprocess.run([sys.executable, '-B', 'scripts/reproduce_front_results.py'], cwd=checkout,
                                   env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        require(completed.returncode == 0, 'front_json_replay_failed')
        front = json.loads(completed.stdout.decode('utf-8'))
        require(front.get('status') == 'passed' and front.get('cases') == 60
                and all(front.get(key) == 0 for key in ('new_ocr_calls', 'new_model_api_calls', 'new_network_calls', 'images_read'))
                and front.get('methods') == {'before': {'included': 30, 'correct_auto': 1, 'wrong_auto': 0},
                                             'after': {'included': 33, 'correct_auto': 1, 'wrong_auto': 0}},
                'front_replay_metrics_changed')
        report['front_results'] = {'cases': 60, 'methods': front['methods'], 'quick_eligible': front['quick_eligible']}
        checks['front_json_metrics_recomputed'] = True
        require(not (checkout / '.local/credentials').exists(), 'credential_storage_created')
        require((checkout / '.local/accounts.sqlite').is_file(), 'temporary_account_database_missing')
        checks['temporary_database_only_no_credentials'] = True
        report['status'] = 'passed'
    except CheckFailure as error:
        report['failure_code'] = str(error)
    except Exception as error:
        report['failure_code'] = type(error).__name__
    finally:
        try:
            stop(process)
            report['temporary_server_stopped'] = process is None or process.poll() is not None
        except Exception:
            report.update(status='failed', failure_code='temporary_server_stop_failed')
        if log:
            log.close()
        if temporary:
            try:
                # Only this verified, newly created tempfile directory is removed.
                temporary.cleanup()
                report['temporary_checkout_removed'] = not Path(temporary.name).exists()
            except OSError:
                report.update(status='failed', failure_code='temporary_checkout_cleanup_failed')
        else:
            report['temporary_checkout_removed'] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=ROOT, help='Project containing package_manifest.json.')
    parser.add_argument('--report', type=Path, help='Report path; default is PROJECT/.local/submission_checks/latest.json.')
    args = parser.parse_args()
    project = args.project.resolve()
    result = run(project)
    target = args.report or project / '.local/submission_checks/latest.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': result['status'], 'checks_passed': sum(result['checks'].values()),
                      **({'failure_code': result['failure_code']} if 'failure_code' in result else {})}, ensure_ascii=False))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
