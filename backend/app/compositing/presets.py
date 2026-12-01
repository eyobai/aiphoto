"""Export sizes. Each preset also says where the product goes by default.

`box` is the largest area the product may fill, as fractions of (width, height).
`baseline` (floor placement) is where the product's bottom edge sits, as a fraction of height:
AI scenes are prompted to have an empty surface in the lower middle, so the product stands on it.
"""

from dataclasses import dataclass
from typing import Literal

Placement = Literal["floor", "center"]
ShadowMode = Literal["none", "contact", "soft"]


@dataclass(frozen=True)
class ExportPreset:
    slug: str
    width: int
    height: int
    label_en: str
    label_am: str
    placement: Placement
    box: tuple[float, float]
    baseline: float
    shadow: ShadowMode
    max_bytes: int  # re-encode with lower quality until the file fits

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    @property
    def aspect_ratio(self) -> str:
        from math import gcd

        g = gcd(self.width, self.height)
        return f"{self.width // g}:{self.height // g}"


PRESETS: dict[str, ExportPreset] = {
    p.slug: p
    for p in (
        ExportPreset(
            "instagram_square", 1080, 1080, "Instagram / Facebook 1:1", "ኢንስታግራም / ፌስቡክ 1:1",
            "floor", (0.72, 0.68), 0.88, "contact", 1_500_000,
        ),
        ExportPreset(
            "instagram_portrait", 1080, 1350, "Instagram / Facebook 4:5", "ኢንስታግራም / ፌስቡክ 4:5",
            "floor", (0.74, 0.62), 0.86, "contact", 1_800_000,
        ),
        # TikTok and Stories cover the bottom ~20% with captions and buttons: keep the product above it.
        ExportPreset(
            "story", 1080, 1920, "TikTok / Stories 9:16", "ቲክቶክ / ስቶሪ 9:16",
            "floor", (0.78, 0.48), 0.78, "contact", 2_000_000,
        ),
        # Telegram re-compresses photos to 1280 px on the long side; exporting at exactly that size
        # avoids a second resample. Portrait takes more of the chat screen than square.
        ExportPreset(
            "telegram", 1024, 1280, "Telegram post", "የቴሌግራም ፖስት",
            "floor", (0.74, 0.62), 0.86, "contact", 1_500_000,
        ),
        # Pure white (#FFFFFF), product large and centred, no shadow: what marketplaces accept.
        ExportPreset(
            "marketplace_white", 2000, 2000, "White background (marketplace)", "ነጭ ዳራ (ገበያ)",
            "center", (0.85, 0.85), 0.5, "none", 3_000_000,
        ),
    )
}  # fmt: skip
