"""Freeze source-paired development/evaluation photos without running recognition.

Only public HACCP image URLs are fetched. Keys, accounts, camera frames and model
APIs are never opened. Source-linked expectations are drafts, not human gold.
"""
import argparse
import concurrent.futures
from datetime import datetime, timezone
import hashlib
from functools import lru_cache
import io
import json
from pathlib import Path
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, ImageStat

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'experiments/front_evaluation_20261201_v2'
PRIVATE = ROOT / '.local/front_evaluation_20261201'
SEED = 20261208
MAX_BYTES = 4_000_000
ALLOWED_HOSTS = {'www.haccp.or.kr', 'haccp.or.kr'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def text(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


def family_key(name):
    # Deliberately broad grouping: the first three name characters, globally,
    # keeps known flavour/quantity variants and many entire brands together.
    # This is a reproducible leakage precaution, not a perfect brand ontology.
    return re.sub(r'나초(?!코|콜릿)', '나쵸', text(name))[:3]


def public_url(url):
    parsed = urllib.parse.urlparse(url)
    if (parsed.scheme not in {'http', 'https'} or parsed.hostname not in ALLOWED_HOSTS
            or parsed.username or parsed.password or parsed.port not in {None, 80, 443}
            or not parsed.path.startswith('/fresh/prdimg/') or parsed.query or parsed.fragment):
        raise ValueError('not_an_allowed_public_image_url')
    return urllib.parse.urlunparse(parsed._replace(scheme='https', netloc=parsed.hostname))


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, public_url(newurl))


def image_properties(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError('empty_or_oversized_image')
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > 16_000_000:
            raise ValueError('excessive_pixel_count')
        source.verify()
    with Image.open(io.BytesIO(data)) as source:
        width, height = source.size
        if min(width, height) < 64:
            raise ValueError('image_side_below_64_pixels')
        gray = ImageOps.grayscale(source).resize((9, 8))
        pixels = list(gray.get_flattened_data() if hasattr(gray, 'get_flattened_data') else gray.getdata())
        difference = 0
        for y in range(8):
            for x in range(8):
                difference = (difference << 1) | (pixels[y * 9 + x] > pixels[y * 9 + x + 1])
        return {'width': width, 'height': height, 'format': source.format,
                'image_sha256': digest(data), 'difference_hash': f'{difference:016x}', 'bytes': len(data)}


def fetch_image(product, slot='front'):
    url = product['front_url' if slot == 'front' else 'label_url']
    target = PRIVATE / 'images' / (digest(url.encode()) + '.image')
    base = {'product_id': product['product_id'], 'slot': slot, 'source_url': url}
    if target.exists():
        try:
            return {**base, **image_properties(target.read_bytes()), 'status': 'available',
                    'path': target.relative_to(ROOT).as_posix(), 'cache_reused': True, 'requests': 0}
        except (OSError, ValueError):
            return {**base, 'status': 'failed', 'reason': 'invalid_existing_download', 'requests': 0}
    requests = 0
    for attempt in range(2):
        try:
            requests += 1
            opener = urllib.request.build_opener(SafeRedirect())
            request = urllib.request.Request(public_url(url), headers={'User-Agent': 'EYES-local-research/1.0'})
            with opener.open(request, timeout=12) as response:
                public_url(response.geturl())
                if int(response.headers.get('Content-Length', '0')) > MAX_BYTES:
                    raise ValueError('image_size_limit')
                data = response.read(MAX_BYTES + 1)
            properties = image_properties(data)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix('.tmp.' + product['product_id'])
            temporary.write_bytes(data)
            temporary.replace(target)
            return {**base, **properties, 'status': 'available',
                    'path': target.relative_to(ROOT).as_posix(), 'cache_reused': False, 'requests': requests}
        except urllib.error.HTTPError as error:
            reason = 'http_' + str(error.code)
            retry = error.code in {408, 429, 500, 502, 503, 504}
        except (TimeoutError, urllib.error.URLError) as error:
            reason = 'timeout_or_connection_error'
            retry = True
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            reason = str(error) if isinstance(error, ValueError) else type(error).__name__
            retry = False
        if not retry or attempt:
            return {**base, 'status': 'failed', 'reason': reason, 'requests': requests}
        time.sleep(1)


@lru_cache(maxsize=1200)
def color_thumbnail(path):
    with Image.open(ROOT / path) as source:
        return source.convert('RGB').resize((64, 64))


def near_duplicate(a, b):
    if (int(a['difference_hash'], 16) ^ int(b['difference_hash'], 16)).bit_count() > 2:
        return False
    # Shape hashes alone confuse unrelated milk cartons on white backgrounds.
    # Also require nearly identical RGB pixels (JPEG/re-encoding tolerance).
    difference = ImageChops.difference(color_thumbnail(a['path']), color_thumbnail(b['path']))
    return sum(ImageStat.Stat(difference).mean) / 3 <= 2


def freeze_protocol():
    products = read(ROOT / 'data/products/haccp_verified.json')
    sources = read(ROOT / 'data/products/haccp_source_records.json')
    known_names = set()
    known_ids = set()
    known_hashes = set()
    for filename in ['experiments/front_auto_v2/dataset.json', 'experiments/front_speed_v3/additional/dataset.json']:
        for case in read(ROOT / filename):
            known_names.add(case['name'])
            if case.get('expected_id'):
                known_ids.add(case['expected_id'])
            known_hashes.add(case['image_sha256'])
    for case in read(ROOT / 'data/manifests/service_verification_v1.json')['samples']:
        known_names.add(case['name'])
    known_names.update(p['name'] for p in read(ROOT / 'data/products/catalog.json'))
    known_names.update(['도도한나쵸 치즈맛', '허니버터칩'])
    excluded_families = sorted({family_key(name) for name in known_names})
    universe = []
    for product in sorted(products, key=lambda x: x['id']):
        raw = sources[product['source']['sha256']]['record']
        group = family_key(product['name'])
        universe.append({'product_id': product['id'], 'name': product['name'],
                         'quantity': product['quantity'], 'category': product['catalog_group'],
                         'family_group': group, 'source_sha256': product['source']['sha256'],
                         'front_url': public_url(raw['imgurl1']), 'label_url': public_url(raw['imgurl2']),
                         'known_development_family': group in excluded_families or product['id'] in known_ids,
                         'selection_rank': digest(f'{SEED}|{product["catalog_group"]}|{group}'.encode())})
    protocol = {'version': 'front_evaluation_20261201_v2', 'seed': SEED,
                'database_sha256': digest((ROOT / 'data/products/haccp_verified.json').read_bytes()),
                'source_records_sha256': digest((ROOT / 'data/products/haccp_source_records.json').read_bytes()),
                'known_development_names': sorted(known_names), 'known_image_sha256': sorted(known_hashes),
                'excluded_development_families': excluded_families,
                'development_target_per_category': 10, 'evaluation_target_per_category': 30,
                'categories': ['snack', 'beverage'], 'maximum_download_bytes': MAX_BYTES,
                'technical_exclusion_only': ['download_failure', 'invalid_image', 'side_below_64px',
                                             'duplicate_or_near_duplicate_across_splits', 'known_development_family'],
                'no_recognition_based_exclusions': True,
                'selection': 'SHA256(seed|category|first3-NFKC-name-family) order; one product per family; '
                             'first 10 new families/category development, next 30 evaluation, remainder reserve. '
                             'Exact-name/URL/byte-hash and near-image duplicates are kept in one component. '
                             'Near-image means dHash distance<=2 AND mean absolute RGB difference<=2/255 on 64px thumbnails. '
                             'Availability is checked before selection. No OCR or VLM is run.',
                'review_scope': 'Source-paired draft only. Assistant visual review and independent human review are separate. '
                                'A balanced public-source sample is not representative of all products or physical cameras.',
                'preinference_revision': 'v1 shape-hash-only grouping merged unrelated cartons. '
                                        'Documented photo diagnostic before any inference; v1 files retained. '
                                        'v2 requires pixel similarity as well, without using recognition outcomes.',
                'universe': universe}
    path = REPORT / 'protocol.json'
    if path.exists():
        if read(path) != protocol:
            raise ValueError('Frozen protocol changed; create a new version instead of overwriting it.')
    else:
        save(path, protocol)
    return protocol


def collect(protocol, slots=('front',), selected=None):
    products = selected or protocol['universe']
    for slot in slots:
        path = REPORT / (slot + '_availability.json')
        previous = read(path) if path.exists() else {'results': []}
        rows = {x['product_id']: x for x in previous['results']}
        # Reuse recorded failures as well: explicitly bounded, reproducible runs.
        todo = [p for p in products if p['product_id'] not in rows]
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            jobs = {executor.submit(fetch_image, product, slot): product for product in todo}
            for future in concurrent.futures.as_completed(jobs):
                product = jobs[future]
                try:
                    result = future.result()
                except Exception as error:
                    result = {'product_id': product['product_id'], 'slot': slot, 'status': 'failed',
                              'reason': 'unexpected_' + type(error).__name__, 'requests': 0}
                rows[result['product_id']] = result
                data = {'updated_at_utc': datetime.now(timezone.utc).isoformat(), 'slot': slot,
                        'available': sum(x['status'] == 'available' for x in rows.values()),
                        'failed': sum(x['status'] != 'available' for x in rows.values()),
                        'requests': sum(x.get('requests', 0) for x in rows.values()),
                        'results': sorted(rows.values(), key=lambda x: x['product_id'])}
                save(path, data)
                if len(rows) % 25 == 0 or len(rows) == len(products):
                    print(json.dumps({k: v for k, v in data.items() if k != 'results'}, ensure_ascii=False), flush=True)


def select(protocol, availability):
    photos = {r['product_id']: r for r in availability['results'] if r['status'] == 'available'}
    products = protocol['universe']
    parent = {p['product_id']: p['product_id'] for p in products}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        a, b = find(a), find(b)
        parent[max(a, b)] = min(a, b)
    for field in ['family_group', 'front_url', 'normalized_name']:
        seen = {}
        for p in products:
            value = text(p['name']) if field == 'normalized_name' else p[field]
            if value in seen:
                union(p['product_id'], seen[value])
            seen[value] = p['product_id']
    photo_list = list(photos.values())
    for i, a in enumerate(photo_list):
        for b in photo_list[:i]:
            if a['image_sha256'] == b['image_sha256'] or near_duplicate(a, b):
                union(a['product_id'], b['product_id'])
    known_hashes = set(protocol['known_image_sha256'])
    blocked = {find(p['product_id']) for p in products if p['known_development_family']
               or photos.get(p['product_id'], {}).get('image_sha256') in known_hashes}
    selected = []
    excluded = []
    used = set()
    counts = {}
    for category in protocol['categories']:
        ordered = sorted([p for p in products if p['category'] == category],
                         key=lambda p: (p['selection_rank'], digest(f'{SEED}|{p["product_id"]}'.encode())))
        for p in ordered:
            photo = photos.get(p['product_id'])
            component = find(p['product_id'])
            reason = ('technical_image_unavailable' if not photo else
                      'known_development_component' if component in blocked else
                      'same_family_or_duplicate_component' if component in used else None)
            if reason:
                excluded.append({'product_id': p['product_id'], 'reason': reason})
                continue
            count = counts.get(category, 0)
            if count >= protocol['development_target_per_category'] + protocol['evaluation_target_per_category']:
                continue
            used.add(component)
            counts[category] = count + 1
            split = 'new_development' if count < protocol['development_target_per_category'] else 'frozen_evaluation'
            selected.append({**p, 'split': split, 'leakage_component': component,
                             'path': photo['path'], 'image_sha256': photo['image_sha256'],
                             'width': photo['width'], 'height': photo['height'],
                             'source_pair_review': 'pending', 'independent_human_reviewed': False,
                             'image_field_reference': {'product_name': None, 'variant': None, 'quantity': None},
                             'source_pair_is_not_image_visible_ground_truth': True})
    return {'protocol_sha256': digest(json.dumps(protocol, ensure_ascii=False, sort_keys=True).encode()),
            'selection_before_inference': True, 'model_calls': 0, 'recognition_runs': 0,
            'counts': {split: {category: sum(p['split'] == split and p['category'] == category for p in selected)
                              for category in protocol['categories']}
                       for split in ['new_development', 'frozen_evaluation']},
            'cases': selected, 'exclusions': excluded,
            'scope': 'Frozen source-paired public-photo sample; no independent human gold or physical-camera claim.'}


def contact_sheets(dataset):
    fonts = Path('C:/Windows/Fonts/malgun.ttf')
    font = ImageFont.truetype(str(fonts), 19)
    small = ImageFont.truetype(str(fonts), 16)
    for split in ['new_development', 'frozen_evaluation']:
        cases = [c for c in dataset['cases'] if c['split'] == split]
        for start in range(0, len(cases), 12):
            page = Image.new('RGB', (1500, 1600), '#eeeeee')
            draw = ImageDraw.Draw(page)
            for offset, case in enumerate(cases[start:start + 12]):
                x, y = (offset % 3) * 500, (offset // 3) * 400
                with Image.open(ROOT / case['path']) as source:
                    image = ImageOps.contain(source.convert('RGB'), (470, 310))
                page.paste(image, (x + (500 - image.width) // 2, y + 5))
                number = start + offset + 1
                label = f'{number:02d} {case["name"]} / {case["quantity"]}'
                draw.text((x + 12, y + 320), label[:32], font=font, fill='#111111')
                if len(label) > 32:
                    draw.text((x + 12, y + 344), label[32:64], font=small, fill='#111111')
                draw.text((x + 12, y + 373), case['product_id'][-12:], font=small, fill='#555555')
            destination = PRIVATE / 'review' / 'v2' / f'{split}_{start // 12 + 1:02d}.jpg'
            destination.parent.mkdir(parents=True, exist_ok=True)
            page.save(destination, quality=93)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=['freeze', 'collect', 'select', 'labels'], required=True)
    args = parser.parse_args()
    protocol = freeze_protocol()
    if args.stage == 'collect':
        collect(protocol)
    if args.stage == 'select':
        dataset = select(protocol, read(REPORT / 'front_availability.json'))
        target = REPORT / 'dataset.json'
        if target.exists() and read(target) != dataset:
            raise ValueError('Do not overwrite a frozen selection; version any changes.')
        save(target, dataset)
        contact_sheets(dataset)
        print(json.dumps({'counts': dataset['counts'], 'recognition_runs': 0}, ensure_ascii=False))
    if args.stage == 'labels':
        dataset = read(REPORT / 'dataset.json')
        collect(protocol, slots=('label',), selected=dataset['cases'])
    if args.stage == 'freeze':
        print(json.dumps({'universe': len(protocol['universe']), 'protocol_frozen': True,
                          'development_families_excluded': len(protocol['excluded_development_families'])}))


if __name__ == '__main__':
    main()
