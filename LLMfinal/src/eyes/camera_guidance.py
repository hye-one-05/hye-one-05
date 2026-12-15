"""Transient local OCR framing hints, never food decisions or cloud calls."""
import io
import re
from statistics import median
from PIL import Image
from .ocr import read_image


def _edge_message(edges):
    """Directions describe the raw camera image, not the user's body."""
    if {'left', 'right'} <= set(edges) or {'top', 'bottom'} <= set(edges):
        return '글자가 화면 양쪽 가장자리에 걸려 있어요. 상품을 카메라에서 조금 멀리 떼어 전체가 들어오게 해 주세요.'
    names = {'left': '왼쪽', 'right': '오른쪽', 'top': '위쪽', 'bottom': '아래쪽'}
    moves = {'left': '오른쪽', 'right': '왼쪽', 'top': '아래쪽', 'bottom': '위쪽'}
    clipped = '과 '.join(names[x] for x in edges)
    direction = '과 '.join(moves[x] for x in edges)
    return f'화면 {clipped}의 글자가 걸려 있어요. 카메라는 고정하고 상품이 화면 {direction}으로 조금 이동하도록 맞춰 주세요.'


def _front_details(lines):
    """A name-like line and printed quantity are framing cues, not identity proof."""
    quantity = re.compile(r'\d+(?:\.\d+)?\s*(?:kg|mg|ml|g|l|그램|밀리리터)\b', re.I)
    heading = re.compile(r'원재료|알레르기|알러지|영양|제조시설|주의사항|소비기한|함유|포함')
    names = [x for x in lines if not heading.search(x['text'])
             and len(re.sub(r'[^가-힣A-Za-z]', '', quantity.sub('', x['text']))) >= 3]
    return bool(names) and any(quantity.search(x['text']) for x in lines)


def inspect_frame(data, additional=False):
    with Image.open(io.BytesIO(data)) as image:
        width, height = image.size
        if width * height > 1_500_000 or min(width, height) < 64:
            raise ValueError('촬영 안내용 이미지 크기가 맞지 않습니다.')
        image = image.convert('RGB')
        image.thumbnail((960, 960))
        width, height = image.size
        stream = io.BytesIO()
        image.save(stream, format='JPEG', quality=85)
    ocr = read_image(stream.getvalue(), cache=False)
    lines = [x for x in ocr['lines'] if x.get('confidence', 0) >= .8 and len(x['text'].strip()) >= 2]
    def answer(code, message, ready=False):
        return {'code': code, 'message': message, 'ready': ready, 'engine': 'local-ocr',
                'text_lines': len(lines), 'readiness_scope': 'framing_only'}
    from .front_orientation import sideways_text
    if sideways_text(ocr):
        return answer('rotated_text','글자가 옆으로 놓여 있어요. 상품을 90도 돌려 글자가 가로가 되도록 맞춘 뒤, 카메라 앞에서 잠시 멈춰 주세요.')
    if not lines:
        return answer('no_text', '아직 상품 글자를 읽지 못했어요. 먼저 글자가 있는 면이 카메라를 향하도록 돌려 주세요. 조금씩 가까이 가져온 뒤 잠시 멈춰 주세요.')
    from .shopping import label_visible
    if additional and not label_visible({'lines': lines}):
        return answer('need_label', '지금은 원재료·알레르기 표시가 보이지 않아요. 상품을 돌려 뒷면이나 옆면의 작은 글씨 부분을 카메라에 비춰 주세요.')
    boxes = [x['polygon'] for x in lines]
    left = min(p[0] for box in boxes for p in box)
    right = max(p[0] for box in boxes for p in box)
    top = min(p[1] for box in boxes for p in box)
    bottom = max(p[1] for box in boxes for p in box)
    edges = []
    if left < width * .015:edges.append('left')
    if right > width * .985:edges.append('right')
    if top < height * .015:edges.append('top')
    if bottom > height * .985:edges.append('bottom')
    if edges:
        return {**answer('text_edge', _edge_message(edges)), 'clipped_edges': edges,
                'coordinate_space': 'unmirrored_camera_pixels'}
    if median(max(p[1] for p in b) - min(p[1] for p in b) for b in boxes) < 12:
        return answer('small_text', '글자가 작게 보여요. 상품을 카메라에 조금씩 가까이 가져와 주세요. 표시 면이 카메라를 정면으로 바라보게 세운 뒤 잠시 멈춰 주세요.')
    if len(lines) < 2:
        return answer('few_text', '상품 글자 일부를 읽었어요. 앞면의 제품명과 용량이 함께 들어오도록 각도를 조금 바꾼 뒤 잠시 고정해 주세요.' if not additional else '표시 글자 일부를 읽었어요. 원재료명과 알레르기 문구가 함께 들어오도록 작은 글씨 부분을 카메라에 비춰 주세요.')
    if not additional and not _front_details(lines):
        return answer('need_identity', '제품명과 용량이 함께 보이도록 앞면을 맞춰 주세요. 직접 촬영하고 확인할 수도 있어요.')
    label_heading = re.compile(r'^(?:원재료명?|알레르기(?:\s*정보)?|알러지|영양(?:성분|정보)|주의사항)\s*[:：]?\s*$')
    label_body = any(not label_heading.fullmatch(x['text'].strip())
                     and len(re.sub(r'[^가-힣A-Za-z]', '', x['text'])) >= 2 for x in lines)
    if additional and not label_body:
        return answer('need_label_details', '표시 제목은 보이지만 내용은 아직 부족해요. 원재료 목록이나 알레르기 문구를 조금 더 가까이 비춰 주세요.')
    return answer('text_ready', '표시 글자 일부를 읽었어요. 원재료명과 알레르기 표시가 잘리지 않도록 상품을 그대로 고정해 주세요. 촬영하면 표시정보를 확인할게요.' if additional else '상품 글자 일부를 읽었어요. 제품명과 맛, 용량이 함께 들어오도록 상품을 그대로 고정해 주세요. 촬영하면 상품을 확인할게요.', True)
