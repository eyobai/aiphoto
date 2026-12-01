"""Run the compositing pipeline on a folder of product photos.

    uv run python -m cli.composite IN_DIR OUT_DIR [options]

Cut-out (--cutout):
  auto       use the image's own transparency if it has any, else `corner`   (default)
  alpha      the inputs are already cut-outs (PNG/WebP with transparency)
  corner     offline approximation for photos on a plain backdrop (the mock provider)
  replicate  BiRefNet on Replicate (needs REPLICATE_API_TOKEN; costs ~$0.003 per photo)

Background (--background), repeatable; each one makes a separate set of exports:
  white | '#RRGGBB' | 'gradient:#a,#b[,angle]' | 'radial:#a,#b' | image:path/to.jpg
  scene:<preset-slug> or prompt:"free text"   AI scene via --scene-provider (mock | gemini | fal)

Writes OUT_DIR/<photo>__<background>__<preset>.jpg and OUT_DIR/contact_sheet.jpg.
"""

import argparse
import io
import re
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from app.compositing import (
    PRESETS,
    CompositeOptions,
    ImageBackground,
    composite,
    encode_jpeg,
    parse_background,
)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def load_photo(path: Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path))


def has_alpha(img: Image.Image) -> bool:
    if img.mode not in ("RGBA", "LA", "PA") and "transparency" not in img.info:
        return False
    return np.asarray(img.convert("RGBA").getchannel("A")).min() < 250


def make_cutout(img: Image.Image, method: str, raw: bytes, mime: str) -> Image.Image:
    from ai_gateway import imaging

    if method == "auto":
        method = "alpha" if has_alpha(img) else "corner"
    if method == "alpha":
        return img.convert("RGBA")
    if method == "corner":
        from ai_gateway.providers.mock import MockBackgroundRemover

        provider = MockBackgroundRemover()
    elif method == "replicate":
        from ai_gateway.providers.replicate_birefnet import ReplicateBiRefNetRemover
        from app.core.config import get_settings

        s = get_settings()
        provider = ReplicateBiRefNetRemover(
            s.replicate_api_token.get_secret_value(), s.replicate_birefnet_version
        )
    else:
        raise SystemExit(f"unknown cut-out method {method}")
    result = provider.remove_background(raw, mime, timeout=60)
    mask, _, _ = imaging.normalise_cutout(result.data, size=img.size, provider=provider.name)
    return Image.open(io.BytesIO(imaging.apply_alpha(raw, mask)))


class SceneSource:
    """Generates (once per aspect ratio) and caches AI backgrounds for scene:/prompt: backgrounds."""

    def __init__(self, provider: str) -> None:
        from app.core.config import get_settings

        s = get_settings()
        if provider == "mock":
            from ai_gateway.providers.mock import MockSceneGenerator

            self.gen = MockSceneGenerator()
        elif provider == "gemini":
            from ai_gateway.providers.gemini import GeminiSceneGenerator

            self.gen = GeminiSceneGenerator(s.gemini_api_key.get_secret_value(), s.gemini_image_model)
        elif provider == "fal":
            from ai_gateway.providers.fal_kontext import FalKontextSceneGenerator

            self.gen = FalKontextSceneGenerator(s.fal_key.get_secret_value(), s.fal_kontext_endpoint)
        else:
            raise SystemExit(f"unknown scene provider {provider}")
        self.cache: dict[tuple[str, str], Image.Image] = {}

    def get(self, spec: str, aspect: str) -> Image.Image:
        from ai_gateway import imaging
        from ai_gateway.prompts import build_scene_prompt
        from ai_gateway.types import SceneRequest

        key = (spec, aspect)
        if key not in self.cache:
            kind, value = spec.split(":", 1)
            prompt = (
                build_scene_prompt(preset=value) if kind == "scene" else build_scene_prompt(user_prompt=value)
            )
            req = SceneRequest(prompt=prompt, aspect_ratio=aspect, seed=1)
            native = imaging.nearest_aspect(aspect, self.gen.supported_aspect_ratios)
            t = time.monotonic()
            raw = self.gen.generate_scene(req, aspect_ratio=native, timeout=90)
            data, _, _ = imaging.normalise_scene(raw.data, aspect=aspect, provider=self.gen.name)
            print(
                f"  scene {spec!r} {aspect} from {self.gen.name} in {time.monotonic() - t:.1f}s (~${raw.cost_usd:.3f})"
            )
            self.cache[key] = Image.open(io.BytesIO(data)).convert("RGB")
        return self.cache[key]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "bg"


def contact_sheet(paths: list[Path], out: Path, thumb: int = 360) -> None:
    if not paths:
        return
    cols = min(5, len(paths))
    rows = (len(paths) + cols - 1) // cols
    label_h = 28
    sheet = Image.new("RGB", (cols * thumb, rows * (thumb + label_h)), (250, 250, 250))
    draw = ImageDraw.Draw(sheet)
    for i, p in enumerate(paths):
        img = Image.open(p)
        img.thumbnail((thumb - 12, thumb - 12))
        cx, cy = (i % cols) * thumb, (i // cols) * (thumb + label_h)
        sheet.paste(img, (cx + (thumb - img.width) // 2, cy + (thumb - img.height) // 2))
        draw.text((cx + 6, cy + thumb + 4), p.stem[-48:], fill=(60, 60, 60), font_size=14)
    sheet.save(out, quality=88)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--background", "-b", action="append", default=None)
    ap.add_argument("--presets", default="all", help="comma list or 'all': " + ", ".join(PRESETS))
    ap.add_argument("--cutout", default="auto", choices=["auto", "alpha", "corner", "replicate"])
    ap.add_argument("--scene-provider", default="mock", choices=["mock", "gemini", "fal"])
    ap.add_argument("--shadow", default="auto", choices=["auto", "none", "contact", "soft"])
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--save-cutouts", action="store_true")
    args = ap.parse_args()

    presets = (
        list(PRESETS.values()) if args.presets == "all" else [PRESETS[p] for p in args.presets.split(",")]
    )
    backgrounds = args.background or ["white", "gradient:#fdfbfb,#e2d1c3"]
    photos = sorted(p for p in args.input.iterdir() if p.suffix.lower() in IMAGE_EXTS)
    if not photos:
        print(f"no images in {args.input}")
        return 1
    args.output.mkdir(parents=True, exist_ok=True)
    scenes = (
        SceneSource(args.scene_provider)
        if any(b.startswith(("scene:", "prompt:")) for b in backgrounds)
        else None
    )
    options = CompositeOptions(shadow=args.shadow, scale=args.scale)
    written: list[Path] = []

    for photo in photos:
        raw = photo.read_bytes()
        img = load_photo(photo)
        mime = {"png": "image/png", "webp": "image/webp"}.get(photo.suffix.lower().lstrip("."), "image/jpeg")
        t = time.monotonic()
        product = make_cutout(img, args.cutout, raw, mime)
        print(f"{photo.name}: cut-out in {time.monotonic() - t:.2f}s")
        if args.save_cutouts:
            product.save(args.output / f"{photo.stem}__cutout.png")

        for bg_spec in backgrounds:
            for preset in presets:
                # The marketplace format is always pure white, whatever background was asked for.
                spec = "white" if preset.slug == "marketplace_white" else bg_spec
                if spec != bg_spec and bg_spec != backgrounds[0]:
                    continue
                if spec.startswith(("scene:", "prompt:")):
                    background = scenes.get(spec, preset.aspect_ratio)
                elif spec.startswith("image:"):
                    background = ImageBackground(Image.open(spec.split(":", 1)[1]))
                else:
                    background = parse_background(spec)
                t = time.monotonic()
                result = composite(product, background, preset, options)
                data = encode_jpeg(result.image, preset.max_bytes)
                out = args.output / f"{photo.stem}__{slug(spec)}__{preset.slug}.jpg"
                out.write_bytes(data)
                written.append(out)
                print(
                    f"  {out.name:70} {preset.width}x{preset.height} {len(data) / 1024:6.0f} KB {time.monotonic() - t:5.2f}s"
                )

    contact_sheet(written, args.output / "contact_sheet.jpg")
    print(f"\n{len(written)} images -> {args.output}  (overview: {args.output / 'contact_sheet.jpg'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
