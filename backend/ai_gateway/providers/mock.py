"""Local mock providers for tests and offline development. Deterministic, free, no network.

Behaviour can be scripted per instance (fail N times, always fail, delay, refuse) so gateway
fallback paths can be tested.
"""

import hashlib
import io
import time
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

from ai_gateway.errors import ContentRejected, ProviderError
from ai_gateway.pricing import MOCK_USD
from ai_gateway.types import ProviderImage, SceneRequest, ratio_value


@dataclass
class MockBehaviour:
    fail_times: int = 0  # fail this many calls, then succeed
    always_fail: bool = False
    reject: bool = False  # simulate a safety refusal
    delay_seconds: float = 0.0
    calls: int = field(default=0, init=False)

    def run(self, provider: str, timeout: float) -> None:
        self.calls += 1
        if self.delay_seconds:
            time.sleep(min(self.delay_seconds, timeout + 0.5))
        if self.reject:
            raise ContentRejected(provider, "mock safety refusal")
        if self.always_fail or self.calls <= self.fail_times:
            raise ProviderError(provider, f"mock failure on call {self.calls}")


class MockSceneGenerator:
    model = "mock-scene-v1"

    def __init__(
        self,
        name: str = "mock_scene",
        behaviour: MockBehaviour | None = None,
        supported_aspect_ratios: tuple[str, ...] = ("1:1", "3:4", "4:3", "9:16", "16:9", "4:5", "2:3", "3:2"),
        cost_usd: float = MOCK_USD,
    ) -> None:
        self.name = name
        self.behaviour = behaviour or MockBehaviour()
        self.supported_aspect_ratios = supported_aspect_ratios
        self._cost = cost_usd

    def estimated_cost_usd(self, request: SceneRequest) -> float:
        return self._cost

    def generate_scene(self, request: SceneRequest, *, aspect_ratio: str, timeout: float) -> ProviderImage:
        self.behaviour.run(self.name, timeout)
        long_side = 1024 if request.size == "1K" else 2048
        r = ratio_value(aspect_ratio)
        w, h = (long_side, round(long_side / r)) if r >= 1 else (round(long_side * r), long_side)
        # Vertical gradient between two colours derived from prompt + seed.
        digest = hashlib.sha256(f"{request.prompt}|{request.seed}".encode()).digest()
        top, bottom = (
            np.array(list(digest[0:3]), dtype=np.float32),
            np.array(list(digest[3:6]), dtype=np.float32),
        )
        t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
        arr = (top * (1 - t) + bottom * t).repeat(w, axis=1).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(arr, "RGB").save(buf, "PNG")
        return ProviderImage(buf.getvalue(), "image/png", self.model, self._cost)


class MockBackgroundRemover:
    """Backdrop = border-connected pixels close to the corner colour. Only for photos on a plain
    backdrop; enclosed holes (e.g. inside a mug handle) are kept, unlike a real segmenter."""

    model = "mock-cutout-v1"

    def __init__(self, name: str = "mock_cutout", behaviour: MockBehaviour | None = None) -> None:
        self.name = name
        self.behaviour = behaviour or MockBehaviour()

    def estimated_cost_usd(self) -> float:
        return MOCK_USD

    def remove_background(self, image: bytes, mime_type: str, *, timeout: float) -> ProviderImage:
        self.behaviour.run(self.name, timeout)
        img = Image.open(io.BytesIO(image)).convert("RGB")
        arr = np.asarray(img, dtype=np.int16)
        corners = np.stack([arr[0, 0], arr[0, -1], arr[-1, 0], arr[-1, -1]]).mean(axis=0)
        dist = np.abs(arr - corners).sum(axis=2)
        # Only backdrop-coloured regions connected to the photo border are background, so a light
        # label inside the product is not punched out (closer to how real segmenters behave).
        candidate = (dist < 60).astype(np.uint8)
        _, labels = cv2.connectedComponents(candidate, connectivity=4)
        border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
        background = np.isin(labels, border[border != 0]) & (candidate == 1)
        soft = np.clip((dist - 30) * 4, 0, 255)  # antialiased edge inside the background region
        alpha = np.where(background, soft, 255).astype(np.uint8)
        out = img.copy()
        out.putalpha(Image.fromarray(alpha, "L"))
        buf = io.BytesIO()
        out.save(buf, "PNG")
        return ProviderImage(buf.getvalue(), "image/png", self.model, MOCK_USD)


class MockTextGenerator:
    """Returns a scripted JSON answer (default: no angles, so the director falls back to its own rules)."""

    model = "mock-text-v1"

    def __init__(
        self, name: str = "mock_text", answer: str = '{"angles": []}', behaviour: MockBehaviour | None = None
    ):
        self.name = name
        self.answer = answer
        self.behaviour = behaviour or MockBehaviour()
        self.prompts: list[str] = []

    def estimated_cost_usd(self) -> float:
        return MOCK_USD

    def generate_json(self, prompt: str, *, timeout: float) -> ProviderImage:
        self.behaviour.run(self.name, timeout)
        self.prompts.append(prompt)
        return ProviderImage(self.answer.encode(), "application/json", self.model, MOCK_USD)


class MockSpeechGenerator:
    """A soft tone as long as the text would take to read (~14 characters per second)."""

    model = "mock-tts-v1"
    voices = ("Kore", "Charon")

    def __init__(self, name: str = "mock_tts", behaviour: MockBehaviour | None = None):
        self.name = name
        self.behaviour = behaviour or MockBehaviour()

    def estimated_cost_usd(self, text: str) -> float:
        return MOCK_USD

    def synthesize(self, text: str, *, voice: str, timeout: float) -> ProviderImage:
        from ai_gateway.audio import ensure_wav

        self.behaviour.run(self.name, timeout)
        rate = 24000
        seconds = max(0.6, len(text) / 14)
        t = np.arange(int(rate * seconds)) / rate
        tone = (np.sin(2 * np.pi * (180 if voice == "Charon" else 260) * t) * 0.15 * 32767).astype("<i2")
        return ProviderImage(ensure_wav(tone.tobytes(), rate), "audio/wav", self.model, MOCK_USD)
