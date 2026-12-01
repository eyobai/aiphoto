"""Preparing a cut-out for placement: trim to the product, resize without dark fringes, clean edges."""

import cv2
import numpy as np
from PIL import Image

ALPHA_THRESHOLD = 8  # below this the pixel counts as background when trimming


class EmptyCutout(ValueError):
    pass


def trim(cutout: Image.Image) -> Image.Image:
    """Crop to the product's bounding box (ignoring near-invisible alpha noise)."""
    img = cutout.convert("RGBA")
    alpha = np.asarray(img.getchannel("A"))
    ys, xs = np.nonzero(alpha > ALPHA_THRESHOLD)
    if len(xs) == 0:
        raise EmptyCutout("the cut-out has no visible product")
    return img.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))


def resize_premultiplied(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Resize RGBA with premultiplied alpha, so transparent pixels' colours don't bleed into edges."""
    if img.size == size:
        return img
    return img.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA")


def decontaminate(img: Image.Image, radius: int) -> Image.Image:
    """Remove the old background's colour from semi-transparent edge pixels.

    A soft edge pixel's colour is a mix of product and the original backdrop (e.g. a green halo from
    grass). We replace the colour of partly transparent pixels with the colour of nearby *opaque*
    product pixels (the contaminated pixels themselves are left out of the estimate). Where no
    opaque pixel is near (thin hair-like parts), the original colour is kept. Opaque pixels are
    never touched.
    """
    rgba = np.asarray(img.convert("RGBA"), dtype=np.float32)
    rgb, a = rgba[..., :3], rgba[..., 3] / 255.0
    edge = (a < 0.98) & (a > 0.0)
    if not edge.any():
        return img
    confident = (a >= 0.98).astype(np.float32)
    k = max(3, radius * 2 + 1)
    num = cv2.GaussianBlur(rgb * confident[..., None], (k, k), 0)
    den = cv2.GaussianBlur(confident, (k, k), 0)
    known = edge & (den > 0.02)
    fg = num / np.maximum(den, 1e-4)[..., None]
    out = rgb.copy()
    out[known] = fg[known]
    rgba[..., :3] = out
    return Image.fromarray(np.clip(rgba + 0.5, 0, 255).astype(np.uint8), "RGBA")
