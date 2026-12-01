from dataclasses import dataclass, field
from typing import Literal

AspectRatio = Literal["1:1", "4:5", "3:4", "2:3", "9:16", "16:9", "4:3", "3:2"]
ImageSize = Literal["1K", "2K"]

ASPECT_RATIOS: tuple[str, ...] = ("1:1", "4:5", "3:4", "2:3", "9:16", "16:9", "4:3", "3:2")


def ratio_value(aspect: str) -> float:
    w, h = aspect.split(":")
    return int(w) / int(h)


@dataclass(frozen=True)
class SceneRequest:
    """What to generate. `prompt` is the full provider prompt (built by ai_gateway.prompts)."""

    prompt: str
    aspect_ratio: AspectRatio = "1:1"
    size: ImageSize = "1K"
    # The app sends a new seed for each "Generate" tap and the same seed on retries, so a retry
    # hits the cache instead of paying twice.
    seed: int = 0

    def cache_settings(self) -> dict[str, object]:
        return {"aspect_ratio": self.aspect_ratio, "size": self.size, "seed": self.seed}


@dataclass(frozen=True)
class ProviderImage:
    """Raw provider output before the gateway normalises it."""

    data: bytes
    mime_type: str
    model: str
    cost_usd: float
    meta: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class GatewayImage:
    """Normalised gateway output, already stored."""

    asset_id: str
    storage_key: str
    width: int
    height: int
    provider: str
    model: str
    cache_hit: bool
    cost_usd: float
    credits_spent: int
