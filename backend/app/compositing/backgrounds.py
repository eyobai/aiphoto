"""Non-AI backgrounds: solid colours, gradients, and any image (cover-fitted, never stretched)."""

import math
import re
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

RGB = tuple[int, int, int]

_HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def parse_color(value: str) -> RGB:
    m = _HEX.match(value.strip())
    if not m:
        raise ValueError(f"not a colour: {value!r} (use #RRGGBB)")
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


@dataclass(frozen=True)
class Solid:
    color: RGB


@dataclass(frozen=True)
class LinearGradient:
    start: RGB
    end: RGB
    angle_deg: float = 90.0  # 0 = left to right, 90 = top to bottom


@dataclass(frozen=True)
class RadialGradient:
    inner: RGB
    outer: RGB


@dataclass(frozen=True)
class ImageBackground:
    image: Image.Image


Background = Solid | LinearGradient | RadialGradient | ImageBackground


def render_background(spec: Background, size: tuple[int, int]) -> Image.Image:
    w, h = size
    if isinstance(spec, Solid):
        return Image.new("RGB", size, spec.color)
    if isinstance(spec, ImageBackground):
        img = ImageOps.exif_transpose(spec.image).convert("RGB")
        return ImageOps.fit(img, size, Image.Resampling.LANCZOS, centering=(0.5, 0.5))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if isinstance(spec, LinearGradient):
        a = math.radians(spec.angle_deg)
        dx, dy = math.cos(a), math.sin(a)
        proj = (xx - w / 2) * dx + (yy - h / 2) * dy
        half = abs(w / 2 * dx) + abs(h / 2 * dy)
        t = (proj / (2 * half) + 0.5) if half else np.zeros_like(proj)
        c0, c1 = spec.start, spec.end
    else:  # RadialGradient
        r = np.hypot(xx - w / 2, yy - h / 2)
        t = r / math.hypot(w / 2, h / 2)
        c0, c1 = spec.inner, spec.outer
    t = np.clip(t, 0, 1)[..., None]
    arr = np.array(c0, np.float32) * (1 - t) + np.array(c1, np.float32) * t
    # Light dithering: stops visible banding once the image is JPEG-compressed.
    arr += np.random.default_rng(0).uniform(-0.5, 0.5, arr.shape).astype(np.float32)
    return Image.fromarray(np.clip(arr + 0.5, 0, 255).astype(np.uint8), "RGB")


def parse_background(value: str) -> Background:
    """CLI/template syntax: `white`, `#RRGGBB`, `gradient:#a,#b[,angle]`, `radial:#a,#b`."""
    v = value.strip()
    if v.lower() == "white":
        return Solid((255, 255, 255))
    if v.startswith("gradient:"):
        parts = v.split(":", 1)[1].split(",")
        angle = float(parts[2]) if len(parts) > 2 else 90.0
        return LinearGradient(parse_color(parts[0]), parse_color(parts[1]), angle)
    if v.startswith("radial:"):
        a, b = v.split(":", 1)[1].split(",")[:2]
        return RadialGradient(parse_color(a), parse_color(b))
    return Solid(parse_color(v))
