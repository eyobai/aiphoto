"""Draw a few synthetic "product photos" on plain backdrops, for trying the pipeline without real photos.

uv run python -m cli.make_samples OUT_DIR
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SS = 4  # supersampling for smooth edges


def _shade(img: Image.Image, mask: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Cylindrical light: brighter left-centre, darker at the right edge."""
    x0, _, x1, _ = box
    w, h = img.size
    xs = np.linspace(0, 1, w, dtype=np.float32)
    t = np.clip((xs * w - x0) / max(1, x1 - x0), 0, 1)
    light = 0.75 + 0.45 * np.sin(np.pi * np.clip(t * 1.1 + 0.05, 0, 1)) - 0.25 * t
    arr = np.asarray(img, np.float32) * light[None, :, None]
    shaded = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    return Image.composite(shaded, img, mask)


def _photo(draw_fn, backdrop: tuple[int, int, int], size=(1200, 1500)) -> Image.Image:
    W, H = size[0] * SS, size[1] * SS
    img = Image.new("RGB", (W, H), backdrop)
    mask = Image.new("L", (W, H), 0)
    box = draw_fn(ImageDraw.Draw(img), ImageDraw.Draw(mask), W, H)
    img = _shade(img, mask, box)
    return img.resize(size, Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(0.6))


def bottle(d, m, W, H):
    x0, x1, y0, y1 = int(W * 0.36), int(W * 0.64), int(H * 0.30), int(H * 0.86)
    for dr in (d, m):
        fill = (40, 120, 70) if dr is d else 255
        dr.rounded_rectangle((x0, y0, x1, y1), radius=int(W * 0.06), fill=fill)
        dr.rectangle((int(W * 0.45), int(H * 0.16), int(W * 0.55), y0 + 10), fill=fill)
        dr.rectangle(
            (int(W * 0.44), int(H * 0.12), int(W * 0.56), int(H * 0.17)),
            fill=(200, 170, 60) if dr is d else 255,
        )
    d.rectangle((x0, int(H * 0.50), x1, int(H * 0.68)), fill=(245, 235, 210))
    d.text((int(W * 0.40), int(H * 0.57)), "OIL", fill=(40, 40, 40), font_size=int(H * 0.05))
    return x0, y0, x1, y1


def box(d, m, W, H):
    x0, x1, y0, y1 = int(W * 0.25), int(W * 0.75), int(H * 0.35), int(H * 0.82)
    for dr in (d, m):
        dr.rectangle((x0, y0, x1, y1), fill=(170, 30, 60) if dr is d else 255)
    d.rectangle((x0, int(H * 0.52), x1, int(H * 0.60)), fill=(230, 190, 80))
    return x0, y0, x1, y1


def jar(d, m, W, H):
    x0, x1, y0, y1 = int(W * 0.30), int(W * 0.70), int(H * 0.40), int(H * 0.85)
    for dr in (d, m):
        dr.rounded_rectangle((x0, y0, x1, y1), radius=int(W * 0.08), fill=(150, 90, 40) if dr is d else 255)
        dr.rounded_rectangle(
            (x0 + 20, int(H * 0.34), x1 - 20, y0 + 30), radius=20, fill=(30, 30, 30) if dr is d else 255
        )
    d.ellipse((int(W * 0.40), int(H * 0.55), int(W * 0.60), int(H * 0.70)), fill=(250, 240, 220))
    return x0, int(H * 0.34), x1, y1


def mug(d, m, W, H):
    x0, x1, y0, y1 = int(W * 0.28), int(W * 0.62), int(H * 0.42), int(H * 0.80)
    for dr in (d, m):
        fill = (235, 235, 240) if dr is d else 255
        dr.ellipse(
            (int(W * 0.56), int(H * 0.50), int(W * 0.76), int(H * 0.70)), outline=fill, width=int(W * 0.035)
        )
        dr.rounded_rectangle((x0, y0, x1, y1), radius=int(W * 0.04), fill=fill)
    d.rectangle((x0, int(H * 0.55), x1, int(H * 0.62)), fill=(30, 80, 160))
    return x0, y0, x1, y1


SAMPLES = {
    "bottle": (bottle, (226, 226, 222)),
    "gift_box": (box, (232, 228, 220)),
    "honey_jar": (jar, (215, 225, 230)),
    "mug": (mug, (60, 60, 64)),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    out = ap.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    for name, (fn, backdrop) in SAMPLES.items():
        _photo(fn, backdrop).save(out / f"{name}.jpg", quality=92)
        print(out / f"{name}.jpg")


if __name__ == "__main__":
    main()
