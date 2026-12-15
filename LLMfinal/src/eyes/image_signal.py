"""Conservative pixel-only rejection of essentially constant frames."""
import io
from PIL import Image


def constant_frame(data):
    # A tiny label or a dark photograph can still carry text. Reject only frames
    # whose *full-resolution* channel ranges are <=2, never blur/low confidence.
    with Image.open(io.BytesIO(data)) as image:
        return all(high - low <= 2 for low, high in image.convert('RGB').getextrema())
