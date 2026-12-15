"""Strict pixel-overlap evidence for an unchanged crop and its parent image.

This is not a general photo/object recognizer. Different viewpoints, rescaling,
recompression and visually similar packaging are deliberately not fuzzy-matched.
"""
import hashlib
import io

from PIL import Image, ImageOps, ImageStat

from .config import MAX_IMAGE_PIXELS, MAX_UPLOAD_BYTES

MAX_IDENTITY_SIDE = 1024


def identity_view(data: bytes) -> bytes:
    """Return a bounded lossless view, preserving exact pixels of small inputs."""
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError('이미지 연결 검사 입력이 너무 큽니다.')
    with Image.open(io.BytesIO(data)) as source:
        if source.format not in {'PNG', 'JPEG', 'WEBP'} or source.width * source.height > MAX_IMAGE_PIXELS:
            raise ValueError('지원하지 않는 이미지 연결 검사 입력입니다.')
        view = ImageOps.exif_transpose(source).convert('RGB')
        view.thumbnail((MAX_IDENTITY_SIDE, MAX_IDENTITY_SIDE), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        view.save(output, 'PNG')
        return output.getvalue()


def _exact_containment(small: Image.Image, large: Image.Image) -> list[int] | None:
    width, height = small.size
    if min(width, height) < 128 or width > large.width or height > large.height:
        return None
    if width * height < .25 * large.width * large.height:
        return None  # A shared small logo/banner is not enough evidence.
    if max(ImageStat.Stat(small).stddev) < 15:
        return None  # Blank or nearly uniform images cannot identify a view.
    # Find one distinctive complete row, then require equality of EVERY pixel
    # in the entire candidate rectangle. No similarity threshold or OCR label.
    rows = small.tobytes()
    stride = width * 3
    anchors = [(y, rows[y * stride:(y + 1) * stride]) for y in range(0, height, max(1, height // 12))]
    anchor_y, needle = max(anchors, key=lambda item: len(set(item[1])))
    large_bytes = large.tobytes()
    large_stride = large.width * 3
    candidates = 0
    for y in range(anchor_y, large.height - height + anchor_y + 1):
        row = large_bytes[y * large_stride:(y + 1) * large_stride]
        offset = row.find(needle)
        while offset >= 0:
            if offset % 3 == 0:
                x = offset // 3
                if x + width <= large.width:
                    candidates += 1
                    if candidates > 64:
                        return None  # Repetitive patterns are not useful anchors.
                    top = y - anchor_y
                    if large.crop((x, top, x + width, top + height)).tobytes() == rows:
                        return [x, top, width, height]
            offset = row.find(needle, offset + 1)
    return None


def exact_visual_link(first: bytes, second: bytes, image_ids: list[str]) -> dict | None:
    """Bind pixel-containment evidence to these two extraction image IDs."""
    if len(image_ids) != 2:
        return None
    with Image.open(io.BytesIO(first)) as a, Image.open(io.BytesIO(second)) as b:
        views = [a.convert('RGB'), b.convert('RGB')]
        for child, parent in [(0, 1), (1, 0)]:
            box = _exact_containment(views[child], views[parent])
            if box is not None:
                return {'method': 'exact_pixel_containment_v1', 'image_ids': list(image_ids),
                        'child_index': child, 'parent_index': parent, 'box_in_parent': box,
                        'coordinate_space': 'bounded_lossless_identity_view_pixels',
                        'pixel_sha256': hashlib.sha256(views[child].tobytes()).hexdigest()}
    return None
