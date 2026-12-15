import hashlib
import io
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import MAX_IMAGE_PIXELS, MAX_UPLOAD_BYTES


def prepare_image(data: bytes) -> tuple[bytes, dict]:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError('12MB 이하의 사진을 선택해 주세요.')
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in {'JPEG', 'PNG', 'WEBP'}:
                raise ValueError('JPG, PNG 또는 WEBP 사진을 선택해 주세요.')
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ValueError('사진이 너무 큽니다. 2,500만 화소 이하로 줄여 주세요.')
            image = ImageOps.exif_transpose(source).convert('RGB')
            original_size = list(image.size)
            image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, 'JPEG', quality=92)
            normalized = output.getvalue()
            return normalized, {'original_size': original_size, 'size': list(image.size),
                                'sha256': hashlib.sha256(normalized).hexdigest(), 'coordinate_space': 'normalized_input_pixels'}
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError('사진 파일을 읽을 수 없습니다. 다른 사진을 선택해 주세요.') from error

