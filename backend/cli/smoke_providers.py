"""Call each real AI provider once and save the results. Costs real money (about $0.10 in total).

    uv run python -m cli.smoke_providers --out /tmp/smoke [--photo product.jpg] [--only gemini,fal,replicate]

Reads keys from the environment / .env (GEMINI_API_KEY, FAL_KEY, REPLICATE_API_TOKEN,
REPLICATE_BIREFNET_VERSION). Does not touch the database.
"""

import argparse
import io
import sys
import time
from pathlib import Path

from PIL import Image

from ai_gateway import imaging
from ai_gateway.errors import GatewayError
from ai_gateway.prompts import build_scene_prompt
from ai_gateway.types import SceneRequest
from app.core.config import get_settings


def sample_photo() -> bytes:
    img = Image.new("RGB", (640, 480), (236, 236, 236))
    img.paste((180, 40, 40), (220, 120, 420, 400))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--photo", type=Path)
    ap.add_argument("--only", default="gemini,fal,replicate")
    ap.add_argument("--aspect", default="4:5")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    only = set(args.only.split(","))
    s = get_settings()
    failures = 0

    req = SceneRequest(prompt=build_scene_prompt(preset="wood-table"), aspect_ratio=args.aspect, seed=1234)
    generators = []
    if "gemini" in only:
        from ai_gateway.providers.gemini import GeminiSceneGenerator

        generators.append(
            lambda: GeminiSceneGenerator(s.gemini_api_key.get_secret_value(), s.gemini_image_model)
        )
    if "fal" in only:
        from ai_gateway.providers.fal_kontext import FalKontextSceneGenerator

        generators.append(
            lambda: FalKontextSceneGenerator(s.fal_key.get_secret_value(), s.fal_kontext_endpoint)
        )

    for build in generators:
        try:
            gen = build()
            aspect = imaging.nearest_aspect(req.aspect_ratio, gen.supported_aspect_ratios)
            t = time.monotonic()
            raw = gen.generate_scene(req, aspect_ratio=aspect, timeout=s.ai_provider_timeout_seconds)
            ms = (time.monotonic() - t) * 1000
            data, w, h = imaging.normalise_scene(raw.data, aspect=req.aspect_ratio, provider=gen.name)
            path = args.out / f"scene_{gen.name}.jpg"
            path.write_bytes(data)
            print(
                f"OK   {gen.name:20} {raw.model:45} asked {aspect} -> {w}x{h}  {ms:6.0f} ms  ~${raw.cost_usd:.3f}  {path}"
            )
        except GatewayError as e:
            failures += 1
            print(f"FAIL {type(e).__name__}: {e}")

    if "replicate" in only:
        from ai_gateway.providers.replicate_birefnet import ReplicateBiRefNetRemover

        photo = args.photo.read_bytes() if args.photo else sample_photo()
        mime = "image/png" if photo[:4] == b"\x89PNG" else "image/jpeg"
        try:
            rem = ReplicateBiRefNetRemover(
                s.replicate_api_token.get_secret_value(), s.replicate_birefnet_version
            )
            size = imaging.open_image(photo, source="input").size
            t = time.monotonic()
            raw = rem.remove_background(photo, mime, timeout=s.ai_provider_timeout_seconds)
            ms = (time.monotonic() - t) * 1000
            mask, _, _ = imaging.normalise_cutout(raw.data, size=size, provider=rem.name)
            path = args.out / "cutout_replicate.png"
            path.write_bytes(imaging.apply_alpha(photo, mask))
            print(
                f"OK   {rem.name:20} {raw.model:45} {size[0]}x{size[1]}  {ms:6.0f} ms  ~${raw.cost_usd:.3f}  {path}"
            )
        except GatewayError as e:
            failures += 1
            print(f"FAIL {type(e).__name__}: {e}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
