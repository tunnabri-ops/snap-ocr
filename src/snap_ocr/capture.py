"""Screen capture of a selected region (mss + Pillow)."""
from __future__ import annotations

from .geometry import Region


def capture_region(region: Region):
    """Return a PIL Image of the given screen region."""
    import mss
    from PIL import Image

    with mss.mss() as sct:
        shot = sct.grab(region.as_mss_monitor())
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def upscale_for_ocr(image, min_width: int = 1200):
    """Small captures OCR badly; upscale (never downscale) before OCR."""
    from PIL import Image

    if image.width >= min_width:
        return image
    scale = min_width / max(1, image.width)
    new_size = (int(image.width * scale), int(image.height * scale))
    return image.resize(new_size, Image.LANCZOS)
