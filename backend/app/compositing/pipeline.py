"""Put a product cut-out on a background and export it.

The product's own pixels are only ever scaled (premultiplied Lanczos). Shadows change only the
background; edge cleanup and light wrap change only a thin rim of semi-transparent pixels.
"""

import io
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from PIL import Image

from app.compositing import cutout as cut
from app.compositing import effects
from app.compositing.backgrounds import Background, render_background
from app.compositing.presets import ExportPreset, Placement, ShadowMode


@dataclass(frozen=True)
class CompositeOptions:
    placement: Placement | None = None  # None = the preset's default
    scale: float = 1.0  # multiplier on the preset's product box (user pinch-zoom)
    offset: tuple[float, float] = (0.0, 0.0)  # move, as fractions of canvas width/height
    shadow: ShadowMode | Literal["auto"] = "auto"
    shadow_strength: float = 1.0
    edge_cleanup: bool = True
    light_wrap: float = 0.35  # 0 = off


@dataclass(frozen=True)
class CompositeResult:
    image: Image.Image
    product_box: tuple[int, int, int, int]  # x, y, w, h on the canvas
    meta: dict[str, object] = field(default_factory=dict)


def place(
    product_size: tuple[int, int], preset: ExportPreset, options: CompositeOptions
) -> tuple[int, int, int, int]:
    """Where the product goes and how big: (x, y, w, h). Aspect ratio of the product is kept."""
    cw, ch = preset.size
    pw, ph = product_size
    max_w, max_h = preset.box[0] * cw * options.scale, preset.box[1] * ch * options.scale
    s = min(max_w / pw, max_h / ph)
    w, h = max(1, round(pw * s)), max(1, round(ph * s))
    x = round((cw - w) / 2 + options.offset[0] * cw)
    placement = options.placement or preset.placement
    if placement == "floor":
        y = round(preset.baseline * ch - h + options.offset[1] * ch)
    else:
        y = round((ch - h) / 2 + options.offset[1] * ch)
    return x, y, w, h


def composite(
    product: Image.Image,
    background: Background | Image.Image,
    preset: ExportPreset,
    options: CompositeOptions = CompositeOptions(),
) -> CompositeResult:
    size = preset.size
    bg_img = background if isinstance(background, Image.Image) else render_background(background, size)
    if bg_img.size != size:
        from app.compositing.backgrounds import ImageBackground

        bg_img = render_background(ImageBackground(bg_img), size)
    bg = np.asarray(bg_img.convert("RGB"), dtype=np.float32)

    trimmed = cut.trim(product)
    box = place(trimmed.size, preset, options)
    x, y, w, h = box
    scaled = cut.resize_premultiplied(trimmed, (w, h))
    if options.edge_cleanup:
        scaled = cut.decontaminate(scaled, radius=max(2, round(min(w, h) * 0.01)))

    # Product layer on a canvas-sized transparent sheet (handles products partly off-canvas).
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    layer.paste(scaled, (x, y))
    arr = np.asarray(layer, dtype=np.float32)
    rgb, alpha = arr[..., :3], arr[..., 3] / 255.0

    mode = preset.shadow if options.shadow == "auto" else options.shadow
    if mode == "contact":
        bg = effects.apply_shadow(bg, effects.contact_shadow(size, box, options.shadow_strength))
    elif mode == "soft":
        bg = effects.apply_shadow(bg, effects.soft_shadow(alpha, box, options.shadow_strength))

    if options.light_wrap > 0:
        rgb = effects.light_wrap(
            rgb, alpha, bg, width=max(2.0, min(w, h) * 0.012), strength=options.light_wrap
        )

    out = rgb * alpha[..., None] + bg * (1 - alpha[..., None])
    image = Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8), "RGB")
    return CompositeResult(image=image, product_box=box, meta={"shadow": mode, "preset": preset.slug})


def encode_jpeg(image: Image.Image, max_bytes: int, quality: int = 90) -> bytes:
    """Progressive JPEG with no metadata; lowers quality in steps until it fits max_bytes."""
    q = quality
    while True:
        buf = io.BytesIO()
        image.convert("RGB").save(
            buf, "JPEG", quality=q, optimize=True, progressive=True, subsampling="4:2:0"
        )
        data = buf.getvalue()
        if len(data) <= max_bytes or q <= 60:
            return data
        q -= 5


def export(
    product: Image.Image,
    background: Background | Image.Image,
    preset: ExportPreset,
    options: CompositeOptions = CompositeOptions(),
) -> bytes:
    return encode_jpeg(composite(product, background, preset, options).image, preset.max_bytes)
