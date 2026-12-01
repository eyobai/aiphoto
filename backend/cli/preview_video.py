"""Render sample videos offline (mock cut-out and voice, no AI costs) to check motion and layouts.

    uv run python -m cli.preview_video OUT_DIR PHOTO [PHOTO ...] [--aspects 9:16,16:9,1:1,4:5] [--lang am]

Writes one MP4 per aspect and angle, plus frames.jpg: a strip of frames from each video.
"""

import argparse
import io
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw

from ai_gateway import imaging
from ai_gateway.providers.mock import MockBackgroundRemover, MockSpeechGenerator
from app.services.templates import Brand
from app.video.director import Brief, rule_angles
from app.video.render import VideoInputs, VideoRenderer


def cutout(path: Path) -> Image.Image:
    raw = path.read_bytes()
    size = Image.open(io.BytesIO(raw)).size
    result = MockBackgroundRemover().remove_background(raw, "image/jpeg", timeout=10)
    mask, _, _ = imaging.normalise_cutout(result.data, size=size, provider="mock")
    return Image.open(io.BytesIO(imaging.apply_alpha(raw, mask)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("photos", type=Path, nargs="+")
    ap.add_argument("--aspects", default="9:16,16:9,1:1,4:5")
    ap.add_argument("--lang", default="am", choices=["am", "en"])
    ap.add_argument("--angle", default="offer", choices=["showcase", "offer", "story"])
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    products = [cutout(p) for p in args.photos]
    brand = Brand(shop_name="Abeba Shop", telegram="abebashop", phone="0911 234 567")
    strips = []
    for aspect in args.aspects.split(","):
        brief = Brief(
            product="የወይራ ዘይት" if args.lang == "am" else "Olive oil", offer="20% ቅናሽ" if args.lang == "am" else "20% off",
            price="1500", language=args.lang, aspect=aspect, duration=8, photo_count=len(products),
            use_ai_background=False, vibe="festive",
        )  # fmt: skip
        board = next(a for a in rule_angles(brief) if a.key == args.angle).storyboard
        voice = (
            MockSpeechGenerator().synthesize(board.voiceover.text, voice="Kore", timeout=5).data
            if board.voiceover
            else None
        )
        out = args.out / f"{args.angle}_{aspect.replace(':', 'x')}.mp4"
        t0 = time.monotonic()
        VideoRenderer(
            VideoInputs(board, products, brand=brand, voice_wav=voice, watermark="AI Photo")
        ).render(out)
        print(f"{out.name}: {time.monotonic() - t0:.1f} s, {out.stat().st_size // 1024} KB")
        frames = []
        for t in (0.25, 1.0, 2.0, 3.6, 4.6, 6.0, 7.5):
            png = subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                capture_output=True, check=True,
            ).stdout  # fmt: skip
            frames.append(Image.open(io.BytesIO(png)).convert("RGB"))
        h = 300
        row = Image.new("RGB", (sum(round(f.width * h / f.height) + 6 for f in frames), h + 22), "white")
        x = 0
        for t, f in zip((0.25, 1.0, 2.0, 3.6, 4.6, 6.0, 7.5), frames, strict=True):
            f = f.resize((round(f.width * h / f.height), h))
            row.paste(f, (x, 22))
            ImageDraw.Draw(row).text((x + 3, 3), f"{aspect} t={t}", fill="black", font_size=14)
            x += f.width + 6
        strips.append(row)
    sheet = Image.new("RGB", (max(s.width for s in strips), sum(s.height + 8 for s in strips)), "white")
    y = 0
    for s in strips:
        sheet.paste(s, (0, y))
        y += s.height + 8
    sheet.save(args.out / "frames.jpg", quality=85)
    print(args.out / "frames.jpg")


if __name__ == "__main__":
    main()
