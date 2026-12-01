"""Text for server renders: per-character font fallback (Noto Sans Ethiopic has no digits or %, Latin fonts
have no Ge'ez), word wrap and line layout matching the web renderer (wrap at 92% width, 1.2 line height)."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = Path(__file__).parent / "fonts"
FILES = {
    ("NotoSansEthiopic", False): "NotoSansEthiopic-Regular.ttf",
    ("NotoSansEthiopic", True): "NotoSansEthiopic-Bold.ttf",
    ("NotoSerifEthiopic", False): "NotoSerifEthiopic-Regular.ttf",
    ("NotoSerifEthiopic", True): "NotoSerifEthiopic-Bold.ttf",
    ("AbyssinicaSIL", False): "AbyssinicaSIL-Regular.ttf",
    ("AbyssinicaSIL", True): "AbyssinicaSIL-Regular.ttf",
    ("NotoSans", False): "NotoSans-Regular.ttf",
    ("NotoSans", True): "NotoSans-Bold.ttf",
    ("BebasNeue", False): "BebasNeue-Regular.ttf",
    ("BebasNeue", True): "BebasNeue-Regular.ttf",
}
FALLBACK = ("NotoSansEthiopic", "NotoSans")  # same order as the clients


@lru_cache(maxsize=32)
def _cmap(path: str) -> frozenset[int]:
    return frozenset(TTFont(path, lazy=True).getBestCmap())


@lru_cache(maxsize=128)
def _font(path: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px, layout_engine=ImageFont.Layout.RAQM)


def _chain(family: str, bold: bool) -> list[str]:
    families = [family, *[f for f in FALLBACK if f != family]]
    return [str(FONT_DIR / FILES[(f, bold)]) for f in families]


def runs(text: str, family: str, bold: bool) -> list[tuple[str, str]]:
    """Split text into (path, substring) runs, each drawn with the first font that has its characters."""
    chain = _chain(family, bold)
    out: list[tuple[str, str]] = []
    for ch in text:
        path = next((p for p in chain if ord(ch) in _cmap(p) or ch.isspace()), chain[0])
        if out and out[-1][0] == path:
            out[-1] = (path, out[-1][1] + ch)
        else:
            out.append((path, ch))
    return out


def measure(text: str, family: str, bold: bool, px: int) -> float:
    return sum(_font(p, px).getlength(s) for p, s in runs(text, family, bold))


def wrap(text: str, family: str, bold: bool, px: int, max_width: float) -> list[str]:
    """Greedy word wrap, breaking inside words longer than a line; explicit newlines kept."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            candidate = f"{line} {word}" if line else word
            if not line or measure(candidate, family, bold, px) <= max_width:
                line = candidate
            else:
                lines.append(line)
                line = word
            while len(line) > 1 and measure(line, family, bold, px) > max_width:
                cut = len(line) - 1
                while cut > 1 and measure(line[:cut], family, bold, px) > max_width:
                    cut -= 1
                lines.append(line[:cut])
                line = line[cut:]
        lines.append(line)
    return lines


@dataclass(frozen=True)
class TextBlock:
    lines: list[str]
    px: int
    line_height: float
    width: float
    height: float
    pad_x: float
    pad_y: float


def layout(text: str, family: str, bold: bool, px: int, canvas_width: int, pill: bool) -> TextBlock:
    lines = wrap(text, family, bold, px, canvas_width * 0.92)
    line_height = px * 1.2
    text_w = max((measure(line, family, bold, px) for line in lines), default=1) or 1
    pad_x, pad_y = (px * 0.45, px * 0.2) if pill else (0.0, 0.0)
    return TextBlock(
        lines, px, line_height, text_w + 2 * pad_x, len(lines) * line_height + 2 * pad_y, pad_x, pad_y
    )


def draw_line(
    img: Image.Image,
    xy: tuple[float, float],
    line: str,
    family: str,
    bold: bool,
    px: int,
    fill: tuple,
    stroke: int = 0,
) -> None:
    """Draw one line with its left edge at x and its vertical middle at y (optionally outlined)."""
    draw = ImageDraw.Draw(img)
    x, y = xy
    for path, chunk in runs(line, family, bold):
        font = _font(path, px)
        draw.text((x, y), chunk, font=font, fill=fill, anchor="lm", stroke_width=stroke, stroke_fill=fill)
        x += font.getlength(chunk)
