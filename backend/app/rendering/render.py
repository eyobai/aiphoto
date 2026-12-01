"""Render a Document to an image on the server (batch jobs), following the same rules as the web renderer
(web/src/editor/renderer.ts): same geometry, text layout, label pill, watermark. The product goes through the
compositing pipeline (premultiplied resize, edge cleanup, shadows that keep the background hue)."""

import math
from collections.abc import Mapping

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from app.compositing import backgrounds as bgs
from app.compositing import cutout as cut
from app.compositing import effects
from app.rendering import text as txt
from app.services.document import (
    Document,
    ImageBackground,
    LinearBackground,
    LogoLayer,
    ProductLayer,
    RadialBackground,
    SceneBackground,
    SolidBackground,
    TextLayer,
)


class MissingImage(KeyError):
    pass


def _rgba(color: str) -> tuple[int, int, int, int]:
    h = color.lstrip("#")
    if len(h) == 8:  # #AARRGGBB like the clients
        return int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16), int(h[0:2], 16)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255


def render_background(doc: Document, size: tuple[int, int], images: Mapping[str, Image.Image]) -> Image.Image:
    bg = doc.background
    match bg:
        case SolidBackground():
            return bgs.render_background(bgs.Solid(_rgba(bg.colors[0])[:3]), size)
        case LinearBackground():
            spec = bgs.LinearGradient(_rgba(bg.colors[0])[:3], _rgba(bg.colors[1])[:3], bg.angle)
            return bgs.render_background(spec, size)
        case RadialBackground():
            return bgs.render_background(
                bgs.RadialGradient(_rgba(bg.colors[0])[:3], _rgba(bg.colors[1])[:3]), size
            )
        case ImageBackground():
            img = images.get(bg.image.key)
            if img is None:
                raise MissingImage(bg.image.key)
            return bgs.render_background(bgs.ImageBackground(img), size)
        case SceneBackground():
            raise ValueError("scene backgrounds must be generated before rendering")
    raise ValueError(f"unknown background {bg!r}")


def _paste_rotated(
    canvas: Image.Image, layer_img: Image.Image, cx: float, cy: float, rotation: float
) -> None:
    if rotation:
        # PIL rotates counter-clockwise for positive angles; documents use clockwise radians.
        layer_img = layer_img.rotate(-math.degrees(rotation), resample=Image.Resampling.BICUBIC, expand=True)
    x = round(cx - layer_img.width / 2)
    y = round(cy - layer_img.height / 2)
    canvas.alpha_composite(layer_img, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))


def _product(canvas: Image.Image, layer: ProductLayer, img: Image.Image, W: int, H: int) -> None:
    trimmed = cut.trim(img)
    w = max(1, round(layer.width * W))
    h = max(1, round(w * trimmed.height / trimmed.width))
    scaled = cut.decontaminate(
        cut.resize_premultiplied(trimmed, (w, h)), radius=max(2, round(min(w, h) * 0.01))
    )
    cx, cy = layer.x * W, layer.y * H
    box = (round(cx - w / 2), round(cy - h / 2), w, h)
    if layer.shadow != "none":
        base = np.asarray(canvas.convert("RGB"), dtype=np.float32)
        if layer.shadow == "contact":
            shadow = effects.contact_shadow((W, H), box, 1.0)
        else:
            sheet = Image.new("L", (W, H), 0)
            sheet.paste(scaled.getchannel("A"), (box[0], box[1]))
            shadow = effects.soft_shadow(np.asarray(sheet, dtype=np.float32) / 255.0, box, 1.0)
        shaded = Image.fromarray(
            np.clip(effects.apply_shadow(base, shadow) + 0.5, 0, 255).astype(np.uint8), "RGB"
        )
        canvas.paste(shaded.convert("RGBA"))
    _paste_rotated(canvas, scaled, cx, cy, layer.rotation)


def _luminance(rgba: tuple[int, int, int, int]) -> float:
    r, g, b, _ = rgba
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255


def _text(canvas: Image.Image, layer: TextLayer, W: int, H: int, halo: bool = False) -> None:
    if not layer.text.strip():
        return
    px = max(1, round(layer.size * W))
    block = txt.layout(layer.text, layer.font, layer.bold, px, W, pill=layer.background is not None)
    bw, bh = math.ceil(block.width), math.ceil(block.height)
    sheet = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    if layer.background:
        ImageDraw.Draw(sheet).rounded_rectangle(
            (0, 0, bw - 1, bh - 1), radius=bh * 0.3, fill=_rgba(layer.background)
        )
    fill = _rgba(layer.color)
    # Over a photo (AI scene) a fixed text colour can vanish: add a soft contrasting halo (as on the web).
    halo_fill = (255, 255, 255, 200) if _luminance(fill) < 0.5 else (0, 0, 0, 170)
    margin = round(px * 0.3) if halo and not layer.background else 0
    sheet = Image.new("RGBA", (bw + 2 * margin, bh + 2 * margin), (0, 0, 0, 0)) if margin else sheet
    glow = Image.new("RGBA", sheet.size, (0, 0, 0, 0)) if margin else None
    for i, line in enumerate(block.lines):
        lw = txt.measure(line, layer.font, layer.bold, px)
        x = margin + {"left": block.pad_x, "right": bw - block.pad_x - lw}.get(layer.align, (bw - lw) / 2)
        y = margin + block.pad_y + block.line_height * (i + 0.5)
        if glow is not None:
            txt.draw_line(
                glow, (x, y), line, layer.font, layer.bold, px, halo_fill, stroke=max(1, round(px * 0.1))
            )
        txt.draw_line(sheet, (x, y), line, layer.font, layer.bold, px, fill)
    if glow is not None:
        glow = glow.filter(ImageFilter.GaussianBlur(px * 0.08))
        glow.alpha_composite(sheet)
        sheet = glow
    _paste_rotated(canvas, sheet, layer.x * W, layer.y * H, layer.rotation)


def _logo(canvas: Image.Image, layer: LogoLayer, img: Image.Image, W: int, H: int) -> None:
    w = max(1, round(layer.width * W))
    h = max(1, round(w * img.height / img.width))
    _paste_rotated(
        canvas,
        cut.resize_premultiplied(img.convert("RGBA"), (w, h)),
        layer.x * W,
        layer.y * H,
        layer.rotation,
    )


def _watermark(canvas: Image.Image, text: str, W: int, H: int) -> None:
    px = round(W * 0.028)
    width = txt.measure(text, "NotoSans", True, px)
    x, y = W - W * 0.03 - width, H - W * 0.03 - px * 0.6
    corner = canvas.crop((int(x), int(y - px * 0.6), int(x + width), int(y + px * 0.6))).convert("L")
    light = (
        (np.asarray(corner, dtype=np.float32).mean() / 255) > 0.6
        if corner.size[0] and corner.size[1]
        else False
    )
    fill = (0, 0, 0, 140) if light else (255, 255, 255, 217)
    sheet = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    txt.draw_line(sheet, (x, y), text, "NotoSans", True, px, fill)
    canvas.alpha_composite(sheet)


def render(
    doc: Document, size: tuple[int, int], images: Mapping[str, Image.Image], watermark: str | None = None
) -> Image.Image:
    """`images` maps ImageRef.key -> decoded image (product cut-outs RGBA, logos, backgrounds)."""
    W, H = size
    canvas = render_background(doc, size, images).convert("RGBA")
    for layer in doc.layers:
        match layer:
            case ProductLayer():
                img = images.get(layer.image.key)
                if img is None:
                    raise MissingImage(layer.image.key)
                _product(canvas, layer, img, W, H)
            case TextLayer():
                _text(canvas, layer, W, H, halo=isinstance(doc.background, ImageBackground))
            case LogoLayer():
                img = images.get(layer.image.key)
                if img is not None:  # a missing logo is skipped, not an error
                    _logo(canvas, layer, img, W, H)
    if watermark:
        _watermark(canvas, watermark, W, H)
    return canvas.convert("RGB")


def product_aspect(img: Image.Image) -> float:
    """Width / height of the visible product (transparent padding ignored): what placement must use."""
    trimmed = cut.trim(img)
    return trimmed.width / trimmed.height


def adapt_to_aspect(doc: Document, target_aspect: float) -> Document:
    """Same rule as the web: shrink sizes when the target is relatively shorter."""
    f = min(1.0, doc.aspect_value / target_aspect)
    if f == 1.0:
        return doc
    layers = []
    for layer in doc.layers:
        if isinstance(layer, TextLayer):
            layers.append(layer.model_copy(update={"size": min(0.4, max(0.015, layer.size * f))}))
        else:
            layers.append(layer.model_copy(update={"width": max(0.03, layer.width * f)}))
    return doc.model_copy(update={"layers": layers})


def marketplace(doc: Document, product_aspect: float) -> Document:
    product = doc.product()
    white = SolidBackground(type="solid", colors=["#FFFFFF"])
    if product is None:
        return doc.model_copy(update={"aspect": "1:1", "background": white, "layers": []})
    width = 0.85 if product_aspect >= 1 else 0.85 * product_aspect
    centred = product.model_copy(
        update={"x": 0.5, "y": 0.5, "rotation": 0.0, "width": width, "shadow": "none"}
    )
    return doc.model_copy(update={"aspect": "1:1", "background": white, "layers": [centred]})
