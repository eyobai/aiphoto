"""Render every template (seed files, or a folder of your own) with a sample product and brand kit.

    uv run python -m cli.preview_templates OUT.jpg [--dir templates/seed] [--photo product.jpg]

Use it to check a new template before uploading it with PUT /api/v1/admin/templates/{slug}.
"""

import argparse
import io
from pathlib import Path

from PIL import Image, ImageDraw

from ai_gateway import imaging
from ai_gateway.providers.mock import MockBackgroundRemover
from app.rendering.render import product_aspect, render
from app.services.document import ImageRef, place_product
from app.services.templates import SEED_DIR, Brand, load_seed_files, resolve


def sample_logo() -> Image.Image:
    img = Image.new("RGBA", (200, 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 199, 159), radius=36, fill=(14, 124, 90, 255))
    d.text((100, 80), "ABC", fill="white", anchor="mm", font_size=64)
    return img


def sample_product(photo: Path | None) -> Image.Image:
    if photo:
        raw = photo.read_bytes()
    else:
        img = Image.new("RGB", (600, 900), (230, 230, 226))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((180, 220, 420, 820), radius=50, fill=(40, 110, 160))
        d.rectangle((260, 120, 340, 230), fill=(40, 110, 160))
        d.rectangle((180, 430, 420, 600), fill=(250, 196, 60))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        raw = buf.getvalue()
    size = Image.open(io.BytesIO(raw)).size
    result = MockBackgroundRemover().remove_background(raw, "image/png", timeout=10)
    mask, _, _ = imaging.normalise_cutout(result.data, size=size, provider="mock")
    return Image.open(io.BytesIO(imaging.apply_alpha(raw, mask)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--dir", type=Path, default=SEED_DIR)
    ap.add_argument("--photo", type=Path)
    args = ap.parse_args()

    product = sample_product(args.photo)
    brand = Brand(
        shop_name="Abeba Shop", telegram="abebashop", phone="0911 234 567", logo=ImageRef(local="logo")
    )
    images = {"product": product, "logo": sample_logo()}
    tiles = []
    for t in load_seed_files(args.dir):
        doc = resolve(t.document, brand, ImageRef(local="product"), price="1,500")
        slot = doc.product()
        placed = place_product(
            ImageRef(local="product"), product_aspect(product), doc.aspect_value, shadow=slot.shadow
        )
        doc = doc.model_copy(
            update={"layers": [placed if layer.type == "product" else layer for layer in doc.layers]}
        )
        w = 540
        tile = render(doc, (w, round(w / doc.aspect_value)), images, watermark=None)
        ImageDraw.Draw(tile).text((8, tile.height - 8), t.slug, fill=(255, 0, 128), anchor="ld", font_size=16)
        tiles.append(tile)
    cols = 5
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 550, rows * (tiles[0].height + 10)), "white")
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % cols) * 550, (i // cols) * (tile.height + 10)))
    sheet.save(args.out, quality=88)
    print(f"{len(tiles)} templates -> {args.out}")


if __name__ == "__main__":
    main()
