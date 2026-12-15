"""Isolated Android integration fixture, never a product-recognition benchmark.

Run with the repository Python environment. The original API handlers and account
policies are used, while accounts/admin/budget storage lives in a temporary
directory and recognition only replays the four named synthetic test images.
No real account store, credentials, OCR model or external generation is used.
"""
from __future__ import annotations

import argparse
import copy
import io
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
SESSION_PATH = ROOT / '.local/android_20261211/fixture_session.json'


def block_external_connections():
    """Permit loopback fixtures only, including DNS resolution attempts."""
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex
    original_resolve = socket.getaddrinfo

    def permitted(host):
        if host in {None, '', 'localhost'}:
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    def connect(sock, address):
        if sock.family in {socket.AF_INET, socket.AF_INET6} and not permitted(address[0]):
            raise RuntimeError('Android fixture blocks external connections')
        return original_connect(sock, address)

    def resolve(host, *args, **kwargs):
        if not permitted(host):
            raise RuntimeError('Android fixture blocks external DNS')
        return original_resolve(host, *args, **kwargs)

    def connect_ex(sock, address):
        if sock.family in {socket.AF_INET, socket.AF_INET6} and not permitted(address[0]):
            raise RuntimeError('Android fixture blocks external connections')
        return original_connect_ex(sock, address)

    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, resolve


def create_fixture(port=8897):
    if 'app' in sys.modules:
        raise RuntimeError('Start this fixture in a new process to isolate the data paths')
    os.environ['EYES_OFFLINE_DEMO'] = '1'
    sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
    from eyes import config
    temporary = tempfile.TemporaryDirectory(prefix='eyes-android-fixture-')
    private = Path(temporary.name)
    config.LOCAL = private
    block_external_connections()

    import app as application
    from eyes import accounts, admin_store, product_db, shopping
    from eyes.evidence import check_observation
    from eyes.imaging import prepare_image
    from eyes.ocr_rules import extract_ocr_observation
    from PIL import Image, ImageDraw, ImageFont
    from fastapi import HTTPException

    # All modules importing LOCAL after the assignment above share this isolated
    # location. Abort rather than accidentally opening a production SQLite file.
    assert accounts.LOCAL == admin_store.LOCAL == config.LOCAL == private
    assert application.offline_demo() and application.api_mode() == 'cache'
    products = [p for p in product_db.load_products() if product_db.fresh(p)]
    if not products:
        temporary.cleanup()
        raise RuntimeError('Fixture needs one currently reviewed public catalog record')
    product = products[0]
    record = product.model_dump(mode='json')
    fixtures = {}
    rows = []
    font_path = next((path for path in (
        Path('C:/Windows/Fonts/malgun.ttf'),
        Path('/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
    ) if path.is_file()), None)
    font = ImageFont.truetype(str(font_path), 24) if font_path else ImageFont.load_default()

    def make_sample(identifier, title, texts, kind):
        image = Image.new('RGB', (960, 640), '#ffffff')
        draw = ImageDraw.Draw(image)
        draw.rectangle((12, 12, 948, 628), outline='#f5bf00', width=6)
        draw.text((50, 34), 'ANDROID TEST FIXTURE - NOT LIVE RECOGNITION', font=font, fill='#222222')
        lines = []
        for index, text in enumerate(texts):
            y = 100 + index * 62
            draw.text((60, y), text, font=font, fill='#111111')
            width = min(830, int(draw.textlength(text, font=font)) + 4)
            lines.append({'id': f'fixture-{index}', 'text': text, 'confidence': 1.0,
                          'polygon': [[60, y], [60 + width, y], [60 + width, y + 32], [60, y + 32]]})
        stream = io.BytesIO()
        image.save(stream, 'PNG')
        data = stream.getvalue()
        path = private / f'{identifier}.png'
        path.write_bytes(data)
        _, metadata = prepare_image(data)
        fixtures[metadata['sha256']] = {'kind': kind, 'lines': lines}
        rows.append({'id': identifier, 'name': title, 'split': 'development',
                     'source_type': 'android_integration_fixture', 'source_url': '',
                     'image_path': str(path), 'partial_image_path': str(path), 'default_view': 'full'})

    make_sample('ANDROID_CATALOG', '테스트 · 상품 DB 조회', [record['name'], record['quantity']], 'catalog')
    make_sample('ANDROID_CANDIDATE', '테스트 · 후보 선택', [record['name'], '후보 선택 흐름을 검사하는 사진임'], 'candidate')
    make_sample('ANDROID_UNKNOWN', '테스트 · DB 없음 및 추가 촬영',
                ['제품명: 안드로이드 시험 과자', '총내용량: 100g', '등록되지 않은 가상 상품임'], 'unknown')
    make_sample('ANDROID_LABEL', '테스트 · 원재료 표시 사진', [
        '제품명: 안드로이드 시험 과자', '총내용량: 100g',
        '원재료명: 밀가루, 설탕, 우유, 대두', '우유, 대두, 밀 함유',
        '이 제품은 땅콩을 사용한 제품과 같은 제조시설에서 제조합니다.', '영양정보 100g당',
        '탄수화물 20g', '당류 12g', '단백질 3g',
    ], 'label')

    def replay(data, profile, previous=None, *, front_mode='full'):
        if front_mode not in {'quick', 'full'}:
            raise ValueError('Unknown fixture front mode.')
        _, metadata = prepare_image(data)
        fixture = fixtures.get(metadata['sha256'])
        if fixture is None:
            raise ValueError('테스트 서버는 테스트 예시 사진만 재생합니다. 실제 촬영은 원래 서비스 서버를 이용해 주세요.')
        if previous and any(item['image_id'] == metadata['sha256'][:16] for item in previous):
            raise ValueError('이미 확인한 사진입니다. 다른 부분이 보이는 테스트 예시를 선택해 주세요.')
        kind = fixture['kind']
        fact = {'image_id': metadata['sha256'][:16], 'image_meta': metadata, 'cache_hit': True,
                'model': 'android-fixture-replay', 'latency_seconds': 0, 'fixture_kind': kind,
                'ocr': {'engine': 'synthetic-fixture-transcript', 'lines': copy.deepcopy(fixture['lines'])},
                'verified': {'values': {}, 'allergens': [], 'sugar': None, 'evidence': []},
                'catalog_record': None, 'is_capture_request': False,
                'catalog_lookup': {'status': 'not_found', 'product': None, 'candidates': [], 'method': None}}
        if kind == 'catalog':
            if not any(p.id == product.id for p in product_db.load_products()):
                raise ValueError('테스트 상품이 관리자 화면에서 일시 중지된 상태입니다.')
            fact.update(catalog_record=copy.deepcopy(record),
                        catalog_lookup={'status': 'matched', 'product': copy.deepcopy(record), 'candidates': [],
                                        'method': 'fixture_replay_not_recognition'})
        elif kind == 'candidate':
            fact['is_capture_request'] = True
            fact['catalog_lookup'].update(status='identity_incomplete', resolution='candidates', front_candidates=[{
                'id': product.id, 'name': product.name, 'quantity': product.quantity,
                'manufacturer': product.manufacturer or product.brand, 'source_sha256': product.source.sha256,
                'reason': '통합 검사용 고정 후보이며 실제 사진 인식 결과가 아님',
            }])
        elif kind == 'unknown':
            fact['is_capture_request'] = True
            fact['verified']['values'].update(product_name='안드로이드 시험 과자', net_quantity='100g')
            fact['catalog_lookup'].update(resolution='catalog_not_found',
                                          recognized_identity={'name': '안드로이드 시험 과자', 'quantity': '100g'})
        else:
            observation = extract_ocr_observation(fact['ocr']).model_dump()
            fact['verified'] = check_observation(observation, fact['ocr'], fact['image_id'])
            fact['observation'] = observation
        facts = copy.deepcopy(list(previous or [])) + [fact]
        result = shopping.describe_facts(facts, profile)
        result.update(analysis_id=uuid.uuid4().hex, cache_hit=True, model='android-fixture-replay',
                      fixture_replay=True, fixture_kind=kind, latency_seconds=0,
                      fixture_notice='통합 검사 예시 재생임. 실제 카메라 인식 성능을 측정한 결과가 아님.',
                      images=[{'image_id': item['image_id'], 'size': item['image_meta']['size']} for item in facts])
        return result, facts

    application.analyze = replay
    application.catalog = lambda: copy.deepcopy(rows)

    def camera_check(data, additional):
        _, metadata = prepare_image(data)
        if metadata['sha256'] not in fixtures:
            raise HTTPException(400, '테스트 예시 사진을 사용해 주세요.')
        return {'code': 'fixture', 'ready': True, 'message': '통합 검사 예시 사진입니다. 직접 촬영한 상품의 인식 결과가 아닙니다.',
                'coordinate_space': 'unmirrored_camera_pixels'}

    application.check_camera_frame = camera_check
    credentials = {}
    for role in ('user', 'admin'):
        username, password = f'android_{role}', secrets.token_urlsafe(20)
        user, token = accounts.register(accounts.RegisterPayload(username=username, password=password,
                                      display_name='앱 검사' if role == 'user' else '검사 관리자'))
        accounts.logout(token)
        if role == 'admin':
            with accounts.database() as db:
                db.execute("INSERT INTO account_controls VALUES (?,'admin',0)", (user['id'],))
        credentials[role] = {'username': username, 'password': password, 'id': user['id']}
    SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    SESSION_PATH.write_text(json.dumps({'base_url': f'http://127.0.0.1:{port}', 'process_id': os.getpid(),
        'temporary_storage': str(private), 'credentials': credentials,
        'sample_ids': [row['id'] for row in rows], 'catalog_product_id': product.id,
        'external_calls_allowed': False, 'production_accounts_opened': False}, ensure_ascii=False, indent=2), encoding='utf-8')

    @application.app.middleware('http')
    async def fixture_notice(request, call_next):
        response = await call_next(request)
        response.headers['X-Eyes-Test-Fixture'] = 'replay-only'
        return response

    # Keep temporary storage alive until the test server exits.
    application.app.state.android_fixture_temporary = temporary
    return application.app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8897)
    options = parser.parse_args()
    if not 1024 <= options.port <= 65535:
        parser.error('Use a local non-privileged port')
    fixture = create_fixture(options.port)
    import uvicorn
    # Credentials are deliberately never printed or checked into the repository.
    print(f'Android integration fixture: http://127.0.0.1:{options.port} (replay only)', flush=True)
    print('Temporary fixture session metadata: .local/android_20261211/fixture_session.json', flush=True)
    uvicorn.run(fixture, host='127.0.0.1', port=options.port, access_log=False)


if __name__ == '__main__':
    main()
