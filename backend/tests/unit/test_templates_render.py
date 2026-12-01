"""Document schema, template filling, server text layout and rendering (no database)."""

import io

import numpy as np
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.rendering import text as txt
from app.rendering.render import adapt_to_aspect, marketplace, product_aspect, render
from app.services.document import Document, ImageRef, place_product
from app.services.templates import Brand, TemplateIn, load_seed_files, resolve

BRAND = Brand(
    shop_name="Abeba Shop",
    telegram="abebashop",
    phone="0911 234 567",
    colors=["#112233"],
    logo=ImageRef(local="logo"),
)


def product_png() -> Image.Image:
    img = Image.new("RGBA", (300, 600), (0, 0, 0, 0))
    ImageDraw.Draw(img).rectangle((100, 50, 199, 549), fill=(30, 90, 200, 255))
    return img


def doc(**overrides) -> Document:
    base = {
        "aspect": "4:5",
        "background": {"type": "solid", "colors": ["#FFFFFF"]},
        "layers": [
            {
                "id": "product",
                "type": "product",
                "x": 0.5,
                "y": 0.55,
                "width": 0.6,
                "image": {"placeholder": "product"},
            },
            {
                "id": "h",
                "type": "text",
                "x": 0.5,
                "y": 0.1,
                "text": "{{price}} ብር",
                "color": "@primary",
                "background": "@secondary",
            },
            {
                "id": "f",
                "type": "text",
                "x": 0.5,
                "y": 0.94,
                "text": "{{shop_name}} · {{telegram}} · {{phone}}",
            },
            {"id": "logo", "type": "logo", "x": 0.1, "y": 0.07, "image": {"brand": "logo"}},
        ],
        "defaults": {"secondary": "#F7B801"},
    }
    return Document.model_validate({**base, **overrides})


# ------------------------------------------------------------------------------- seeds


def test_ten_seed_templates_cover_the_brief() -> None:
    seeds = load_seed_files()
    assert len(seeds) == 10
    assert {t.category for t in seeds} == {"new", "sale", "price", "holiday"}
    assert {"meskel", "genna", "fasika", "enkutatash", "new-stock", "sale", "price-tag"} <= {
        t.slug for t in seeds
    }
    assert all(t.name["en"] and t.name["am"] for t in seeds)


@pytest.mark.parametrize("template", load_seed_files(), ids=lambda t: t.slug)
def test_every_seed_renders_with_a_product_and_brand(template: TemplateIn) -> None:
    filled = resolve(template.document, BRAND, ImageRef(local="p"), price="1,500")
    placed = place_product(ImageRef(local="p"), 0.2, filled.aspect_value)
    filled = filled.model_copy(
        update={"layers": [placed if lay.type == "product" else lay for lay in filled.layers]}
    )
    out = render(
        filled, (432, 540), {"p": product_png(), "logo": Image.new("RGBA", (50, 40), (255, 0, 0, 255))}
    )
    assert out.size == (432, 540)
    assert all("{{" not in getattr(lay, "text", "") for lay in filled.layers)


# ------------------------------------------------------------------------------- schema


@pytest.mark.parametrize(
    "bad",
    [
        {"aspect": "wide"},
        {"aspect": "0:5"},
        {"background": {"type": "solid", "colors": ["red"]}},
        {"background": {"type": "linear", "colors": ["#FFFFFF"]}},
        {"layers": [{"id": "t", "type": "text", "x": 0.5, "y": 0.5, "text": "x", "font": "Comic Sans"}]},
        {"layers": [{"id": "t", "type": "video", "x": 0.5, "y": 0.5}]},
        {"version": 2},
        {"unexpected": 1},
    ],
)
def test_document_rejects_bad_input(bad: dict) -> None:
    with pytest.raises(ValidationError):
        doc(**bad)


def test_template_needs_a_product_slot_and_both_languages() -> None:
    d = doc().model_dump(mode="json")
    with pytest.raises(ValidationError):
        TemplateIn.model_validate({"slug": "x1", "name": {"en": "X"}, "category": "new", "document": d})
    no_slot = {**d, "layers": [layer for layer in d["layers"] if layer["type"] != "product"]}
    with pytest.raises(ValidationError):
        TemplateIn.model_validate(
            {"slug": "x1", "name": {"en": "X", "am": "ኤ"}, "category": "new", "document": no_slot}
        )


# ------------------------------------------------------------------------------ resolve


def test_resolve_fills_brand_price_colours_logo_and_product() -> None:
    out = resolve(doc(), BRAND, ImageRef(asset_id="cut-1"), price="1,500")
    product, headline, footer, logo = out.layers
    assert product.image == ImageRef(asset_id="cut-1")
    assert (headline.text, headline.color, headline.background) == ("1,500 ብር", "#112233", "#F7B801")
    assert footer.text == "Abeba Shop · @abebashop · 0911 234 567"
    assert logo.image == ImageRef(local="logo")
    assert out.defaults == {}


def test_resolve_drops_what_the_seller_has_not_set() -> None:
    out = resolve(doc(), Brand(phone="0911 234 567"))
    texts = [lay.text for lay in out.layers if lay.type == "text"]
    assert texts == ["0911 234 567"]  # no price -> price layer gone; separators tidied
    assert not any(lay.type == "logo" for lay in out.layers)
    assert out.layers[0].image.placeholder == "product"  # no product given: slot kept


def test_resolve_uses_template_then_app_default_colours() -> None:
    out = resolve(doc(), Brand(), price="9")
    assert (out.layers[1].color, out.layers[1].background) == ("#0E7C5A", "#F7B801")


# ---------------------------------------------------------------------------- text/render


def test_font_fallback_per_character() -> None:
    runs = txt.runs("ቅናሽ 20%", "NotoSansEthiopic", True)
    assert [r[1] for r in runs] == ["ቅናሽ ", "20%"]
    assert runs[0][0].endswith("NotoSansEthiopic-Bold.ttf") and runs[1][0].endswith("NotoSans-Bold.ttf")
    # A Latin display font still shows Amharic through the fallback
    assert txt.runs("SALE ሽያጭ", "BebasNeue", True)[-1][0].endswith("NotoSansEthiopic-Bold.ttf")


def test_wrap_keeps_lines_within_width() -> None:
    lines = txt.wrap("እንኳን ለብርሃነ መስቀሉ በዓል አደረሳችሁ እንኳን ለብርሃነ", "NotoSansEthiopic", True, 60, 500)
    assert len(lines) > 1
    assert all(txt.measure(line, "NotoSansEthiopic", True, 60) <= 500 for line in lines)


def test_amharic_text_actually_draws_ink() -> None:
    d = Document.model_validate({
        "aspect": "1:1", "background": {"type": "solid", "colors": ["#FFFFFF"]},
        "layers": [
            {"id": "t", "type": "text", "x": 0.5, "y": 0.5, "text": "መልካም", "color": "#000000", "size": 0.2}
        ],
    })  # fmt: skip
    arr = np.asarray(render(d, (300, 300), {}).convert("L"))
    assert (arr < 100).sum() > 500  # real glyphs, not blank boxes


def test_product_pixels_and_placement() -> None:
    p = product_png()
    assert product_aspect(p) == pytest.approx(100 / 500)
    placed = place_product(ImageRef(local="p"), product_aspect(p), 1.0, shadow="none")
    d = Document.model_validate(
        {
            "aspect": "1:1",
            "background": {"type": "solid", "colors": ["#FFFFFF"]},
            "layers": [placed.model_dump()],
        }
    )
    out = np.asarray(render(d, (500, 500), {"p": p}))
    bottom = max(y for y in range(500) if (out[y, 250] != 255).any())
    assert abs(bottom - 0.86 * 500) <= 2  # stands on the floor line
    assert tuple(out[300, 250]) == (30, 90, 200)  # product colour unchanged


def test_marketplace_and_aspect_adaptation() -> None:
    d = resolve(doc(), BRAND, ImageRef(local="p"), price="1")
    m = marketplace(d, 0.5)
    assert (m.aspect, m.background.colors, len(m.layers)) == ("1:1", ["#FFFFFF"], 1)
    assert (m.layers[0].x, m.layers[0].y, m.layers[0].shadow, m.layers[0].width) == (0.5, 0.5, "none", 0.425)
    square = adapt_to_aspect(d, 1.0)
    assert square.layers[1].size == pytest.approx(d.layers[1].size * 0.8)
    assert adapt_to_aspect(d, 9 / 16) is d


@pytest.mark.parametrize(("bg", "expect_dark"), [("#FFFFFF", True), ("#111111", False)])
def test_watermark_stays_readable(bg: str, expect_dark: bool) -> None:
    d = Document.model_validate(
        {"aspect": "1:1", "background": {"type": "solid", "colors": [bg]}, "layers": []}
    )
    out = np.asarray(render(d, (1000, 1000), {}, watermark="AI Photo").convert("L"))
    corner = out[930:975, 780:975]
    assert (corner.min() < 150) if expect_dark else (corner.max() > 200)
    buf = io.BytesIO()
    Image.fromarray(out).save(buf, "PNG")


def test_text_over_a_photo_gets_a_contrasting_halo() -> None:
    dark = Image.new("RGB", (400, 400), (20, 20, 20))
    layers = [
        {"id": "t", "type": "text", "x": 0.5, "y": 0.5, "text": "Abeba", "color": "#222222", "size": 0.12}
    ]
    on_photo = Document.model_validate(
        {"aspect": "1:1", "background": {"type": "image", "image": {"local": "bg"}}, "layers": layers}
    )
    out = np.asarray(render(on_photo, (400, 400), {"bg": dark}).convert("L"))
    plain = np.asarray(
        render(on_photo.model_copy(update={"layers": []}), (400, 400), {"bg": dark}).convert("L")
    )
    assert out.max() > plain.max() + 100  # the light halo makes dark text stand out on a dark photo
