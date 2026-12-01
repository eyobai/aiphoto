"""Compositing pipeline: sizes, placement, product pixel integrity, shadows, edges, backgrounds, export."""

import io

import numpy as np
import pytest
from PIL import Image

from app.compositing import (
    PRESETS,
    CompositeOptions,
    EmptyCutout,
    ImageBackground,
    LinearGradient,
    RadialGradient,
    Solid,
    composite,
    encode_jpeg,
    parse_background,
    parse_color,
    place,
)
from app.compositing.cutout import decontaminate, resize_premultiplied, trim

GREY = (200, 200, 200)


def product(w: int = 300, h: int = 400, pad: int = 50) -> Image.Image:
    """A textured opaque rectangle (random pixels, so any change is detectable) with transparent padding."""
    rng = np.random.default_rng(1)
    arr = np.zeros((h + 2 * pad, w + 2 * pad, 4), np.uint8)
    arr[pad : pad + h, pad : pad + w, :3] = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
    arr[pad : pad + h, pad : pad + w, 3] = 255
    return Image.fromarray(arr, "RGBA")


def preset_with_box(slug: str, w: int, h: int):
    """A copy of a preset whose box makes the product land at exactly its own size (no resampling)."""
    from dataclasses import replace

    p = PRESETS[slug]
    return replace(p, box=(w / p.width, h / p.height))


def asarray(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.int16)


@pytest.mark.parametrize("slug", list(PRESETS))
def test_every_preset_exports_its_exact_size(slug: str) -> None:
    preset = PRESETS[slug]
    out = composite(product(), Solid(GREY), preset).image
    assert out.size == (preset.width, preset.height)
    assert out.mode == "RGB"


def test_preset_sizes_and_ratios() -> None:
    assert {s: (p.width, p.height, p.aspect_ratio) for s, p in PRESETS.items()} == {
        "instagram_square": (1080, 1080, "1:1"),
        "instagram_portrait": (1080, 1350, "4:5"),
        "story": (1080, 1920, "9:16"),
        "telegram": (1024, 1280, "4:5"),
        "marketplace_white": (2000, 2000, "1:1"),
    }


def test_product_pixels_are_unchanged_when_not_resized() -> None:
    """With shadow, edge cleanup and light wrap all on, the product's interior is bit-exact."""
    prod = product(300, 400)
    preset = preset_with_box("instagram_square", 300, 400)
    res = composite(prod, Solid((30, 120, 90)), preset, CompositeOptions(shadow="contact", light_wrap=0.5))
    x, y, w, h = res.product_box
    assert (w, h) == (300, 400)

    out = asarray(res.image)[y : y + h, x : x + w]
    src = asarray(trim(prod))
    margin = 12  # light wrap may touch only a thin rim
    assert np.array_equal(out[margin:-margin, margin:-margin], src[margin:-margin, margin:-margin])


def test_aspect_ratio_of_product_is_kept_and_fits_the_box() -> None:
    preset = PRESETS["story"]
    x, y, w, h = place((300, 400), preset, CompositeOptions())
    assert abs(w / h - 300 / 400) < 0.01
    assert w <= preset.box[0] * preset.width + 1 and h <= preset.box[1] * preset.height + 1


def test_floor_placement_puts_the_product_bottom_on_the_baseline() -> None:
    preset = PRESETS["instagram_portrait"]
    _, y, w, h = place((300, 400), preset, CompositeOptions())
    assert abs((y + h) - preset.baseline * preset.height) <= 1


def test_center_placement_and_offset() -> None:
    preset = PRESETS["marketplace_white"]
    x, y, w, h = place((300, 400), preset, CompositeOptions())
    assert abs((x + w / 2) - 1000) <= 1 and abs((y + h / 2) - 1000) <= 1
    x2, y2, _, _ = place((300, 400), preset, CompositeOptions(offset=(0.1, -0.05)))
    assert (x2 - x, y2 - y) == (200, -100)


def test_scale_option_scales_the_product() -> None:
    preset = PRESETS["instagram_square"]
    _, _, w1, _ = place((300, 400), preset, CompositeOptions())
    _, _, w2, _ = place((300, 400), preset, CompositeOptions(scale=0.5))
    assert abs(w2 - w1 / 2) <= 1


def test_transparent_padding_is_ignored_when_placing() -> None:
    a = place(trim(product(300, 400, pad=0)).size, PRESETS["instagram_square"], CompositeOptions())
    b = place(trim(product(300, 400, pad=200)).size, PRESETS["instagram_square"], CompositeOptions())
    assert a == b


def test_contact_shadow_darkens_only_below_the_product() -> None:
    preset = PRESETS["instagram_square"]
    with_shadow = composite(product(), Solid(GREY), preset, CompositeOptions(shadow="contact", light_wrap=0))
    without = composite(product(), Solid(GREY), preset, CompositeOptions(shadow="none", light_wrap=0))
    x, y, w, h = with_shadow.product_box
    a, b = asarray(with_shadow.image), asarray(without.image)

    under = (slice(y + h + 2, y + h + 12), slice(x + w // 3, x + 2 * w // 3))
    assert (a[under] < b[under]).all()  # darker right under the product
    assert np.array_equal(a[: y - 20], b[: y - 20])  # nothing above the product changes
    assert np.array_equal(a[:, : x - 40], b[:, : x - 40])  # nor beyond a small blur margin at the sides
    assert np.array_equal(a[:, x + w + 40 :], b[:, x + w + 40 :])


def test_shadow_keeps_background_hue() -> None:
    preset = PRESETS["instagram_square"]
    res = composite(product(), Solid((200, 120, 40)), preset, CompositeOptions(shadow="contact"))
    _, y, w, h = res.product_box
    px = asarray(res.image)[y + h + 3, preset.width // 2]
    assert px[0] > px[1] > px[2]  # still orange-ish, just darker


def test_no_shadow_leaves_background_exact() -> None:
    preset = PRESETS["instagram_square"]
    res = composite(product(), Solid(GREY), preset, CompositeOptions(shadow="none", light_wrap=0))
    x, y, w, h = res.product_box
    arr = asarray(res.image)
    mask = np.ones(arr.shape[:2], bool)
    mask[y - 2 : y + h + 2, x - 2 : x + w + 2] = False
    assert (arr[mask] == GREY).all()


def test_soft_shadow_falls_down_and_right() -> None:
    preset = PRESETS["marketplace_white"]
    res = composite(product(), Solid((255, 255, 255)), preset, CompositeOptions(shadow="soft", light_wrap=0))
    x, y, w, h = res.product_box
    arr = asarray(res.image)
    assert arr[y + h + 10, x + w // 2].mean() < 250  # below
    assert arr[y - 15, x + w // 2].mean() == 255  # above stays white


def test_marketplace_export_is_pure_white_with_large_product() -> None:
    res = composite(product(), Solid((255, 255, 255)), PRESETS["marketplace_white"])
    arr = asarray(res.image)
    for corner in (arr[:50, :50], arr[:50, -50:], arr[-50:, :50], arr[-50:, -50:]):
        assert (corner == 255).all()
    _, _, w, h = res.product_box
    assert max(w / 2000, h / 2000) == pytest.approx(0.85, abs=0.01)


def test_resize_does_not_create_dark_fringes() -> None:
    """Transparent pixels are black (0,0,0,0) here: naive resizing would darken a white product's edge."""
    arr = np.zeros((100, 100, 4), np.uint8)
    arr[20:80, 20:80] = (255, 255, 255, 255)
    small = np.asarray(resize_premultiplied(Image.fromarray(arr, "RGBA"), (33, 33)))
    edge = small[(small[..., 3] > 20) & (small[..., 3] < 235)]
    assert len(edge) and edge[:, :3].min() > 240


def test_decontaminate_removes_old_background_colour_from_soft_edges() -> None:
    """Grey product photographed on green grass: the soft edge pixels carry green. Cleanup removes it."""
    arr = np.zeros((60, 60, 4), np.uint8)
    arr[..., :3] = (128, 128, 128)
    arr[10:50, 10:50, 3] = 255
    arr[10:50, 8:10] = (90, 200, 90, 120)  # half-transparent green fringe on the left
    out = np.asarray(decontaminate(Image.fromarray(arr, "RGBA"), radius=4)).astype(int)
    fringe = out[20:40, 8:10, :3]
    assert (np.abs(fringe[..., 1] - fringe[..., 0]) < 20).all()  # no longer green
    assert np.array_equal(out[12:48, 12:48], arr[12:48, 12:48].astype(int))  # opaque pixels untouched


def test_empty_cutout_is_rejected() -> None:
    with pytest.raises(EmptyCutout):
        composite(Image.new("RGBA", (50, 50), (0, 0, 0, 0)), Solid(GREY), PRESETS["instagram_square"])


def test_image_background_is_cover_fitted_not_stretched() -> None:
    """A wide background with a centred red square: the square must stay square in a portrait export."""
    bg = Image.new("RGB", (1600, 900), (20, 20, 20))
    bg.paste((220, 0, 0), (700, 350, 900, 550))
    preset = PRESETS["story"]
    blue = Image.new("RGBA", (10, 10), (0, 0, 255, 255))
    res = composite(blue, ImageBackground(bg), preset, CompositeOptions(shadow="none", scale=0.01))
    red = np.argwhere((asarray(res.image)[..., 0] > 200) & (asarray(res.image)[..., 1] < 40))
    hgt, wid = np.ptp(red[:, 0]) + 1, np.ptp(red[:, 1]) + 1
    assert abs(hgt / wid - 1) < 0.03
    assert res.image.size == preset.size


def test_gradients() -> None:
    lin = composite(product(10, 10), LinearGradient((0, 0, 0), (255, 255, 255)), PRESETS["instagram_square"],
                    CompositeOptions(shadow="none", scale=0.01))  # fmt: skip
    arr = asarray(lin.image)
    assert arr[2, 540].mean() < 5 and arr[-3, 540].mean() > 250  # top dark, bottom light
    rad = composite(product(10, 10), RadialGradient((255, 255, 255), (0, 0, 0)), PRESETS["instagram_square"],
                    CompositeOptions(shadow="none", scale=0.01))  # fmt: skip
    arr = asarray(rad.image)
    assert arr[540, 300].mean() > arr[5, 5].mean() + 150  # light centre, dark corners


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("white", Solid((255, 255, 255))),
        ("#1f6f5c", Solid((31, 111, 92))),
        ("#fff", Solid((255, 255, 255))),
        ("gradient:#000000,#ffffff", LinearGradient((0, 0, 0), (255, 255, 255), 90.0)),
        ("gradient:#000,#fff,45", LinearGradient((0, 0, 0), (255, 255, 255), 45.0)),
        ("radial:#fff,#000", RadialGradient((255, 255, 255), (0, 0, 0))),
    ],
)
def test_parse_background(text: str, expected) -> None:
    assert parse_background(text) == expected


def test_parse_color_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        parse_color("blue")


def test_jpeg_export_fits_size_limit_and_has_no_metadata() -> None:
    noisy = Image.fromarray(np.random.default_rng(0).integers(0, 256, (1350, 1080, 3), dtype=np.uint8), "RGB")
    data = encode_jpeg(noisy, max_bytes=400_000)
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG" and img.size == (1080, 1350)
    assert len(data) <= 400_000 or img.info.get("progressive")
    assert "exif" not in img.info
