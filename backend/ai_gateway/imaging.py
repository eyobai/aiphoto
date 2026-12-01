"""Normalising provider output so every caller gets the same, predictable format."""

import io
import math

from PIL import Image, ImageOps, UnidentifiedImageError

from ai_gateway.errors import InvalidInput, ProviderError
from ai_gateway.types import ratio_value

MAX_PIXELS = 4096 * 4096


def nearest_aspect(target: str, supported: tuple[str, ...]) -> str:
    if target in supported:
        return target
    t = math.log(ratio_value(target))
    return min(supported, key=lambda a: abs(math.log(ratio_value(a)) - t))


def open_image(data: bytes, *, source: str) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_PIXELS:
            raise ProviderError(source, "image too large")
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        if source == "input":
            raise InvalidInput("input is not a valid image") from e
        raise ProviderError(source, "returned an unreadable image") from e
    return ImageOps.exif_transpose(img)


def center_crop_to_aspect(img: Image.Image, aspect: str) -> Image.Image:
    target = ratio_value(aspect)
    w, h = img.size
    if abs(w / h - target) < 0.005:
        return img
    if w / h > target:  # too wide
        new_w = round(h * target)
        left = (w - new_w) // 2
        return img.crop((left, 0, left + new_w, h))
    new_h = round(w / target)
    top = (h - new_h) // 2
    return img.crop((0, top, w, top + new_h))


def normalise_scene(data: bytes, *, aspect: str, provider: str) -> tuple[bytes, int, int]:
    """Any provider image -> RGB JPEG at the exact aspect ratio asked for."""
    img = center_crop_to_aspect(open_image(data, source=provider).convert("RGB"), aspect)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90, optimize=True, progressive=True)
    return buf.getvalue(), img.width, img.height


def normalise_cutout(data: bytes, *, size: tuple[int, int], provider: str) -> tuple[bytes, int, int]:
    """Any provider cut-out -> RGBA PNG the same size as the input photo.

    Some providers return a resized result or a bare mask; either way only the alpha is taken from
    the provider (resampled to the input size) and the caller re-applies it to the original pixels.
    """
    img = open_image(data, source=provider)
    if img.mode in ("L", "1", "I", "F"):
        alpha = img.convert("L")
    else:
        alpha = img.convert("RGBA").getchannel("A")
    if alpha.size != size:
        alpha = alpha.resize(size, Image.Resampling.LANCZOS)
    if alpha.getextrema() == (0, 0):
        raise ProviderError(provider, "found no subject in the photo")
    buf = io.BytesIO()
    alpha.save(buf, "PNG", optimize=True)
    return buf.getvalue(), size[0], size[1]


def apply_alpha(original: bytes, alpha_png: bytes) -> bytes:
    """Original pixels + provider alpha -> RGBA PNG. The product pixels are never taken from the AI."""
    img = open_image(original, source="input").convert("RGB")
    alpha = Image.open(io.BytesIO(alpha_png)).convert("L")
    if alpha.size != img.size:
        alpha = alpha.resize(img.size, Image.Resampling.LANCZOS)
    img.putalpha(alpha)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
