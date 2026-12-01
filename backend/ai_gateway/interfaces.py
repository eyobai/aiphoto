"""Provider interfaces. Implementations live in ai_gateway.providers and are swappable."""

from typing import Protocol, runtime_checkable

from ai_gateway.types import ProviderImage, SceneRequest


@runtime_checkable
class BackgroundRemover(Protocol):
    name: str
    model: str

    def remove_background(self, image: bytes, mime_type: str, *, timeout: float) -> ProviderImage:
        """Return the subject on a transparent background (RGBA PNG/WebP), same size as the input."""
        ...

    def estimated_cost_usd(self) -> float: ...


@runtime_checkable
class SceneGenerator(Protocol):
    name: str
    model: str
    # Aspect ratios the provider can produce natively; the gateway picks the nearest one and
    # centre-crops to the exact ratio asked for.
    supported_aspect_ratios: tuple[str, ...]

    def generate_scene(self, request: SceneRequest, *, aspect_ratio: str, timeout: float) -> ProviderImage:
        """Generate a background image (no product) from a text prompt."""
        ...

    def estimated_cost_usd(self, request: SceneRequest) -> float: ...


@runtime_checkable
class TextGenerator(Protocol):
    """Small structured-output LLM calls (the video "AI director"). Returns UTF-8 JSON bytes."""

    name: str
    model: str

    def generate_json(self, prompt: str, *, timeout: float) -> ProviderImage: ...

    def estimated_cost_usd(self) -> float: ...


@runtime_checkable
class SpeechGenerator(Protocol):
    """Text to speech. Returns a WAV (mono PCM)."""

    name: str
    model: str
    voices: tuple[str, ...]

    def synthesize(self, text: str, *, voice: str, timeout: float) -> ProviderImage: ...

    def estimated_cost_usd(self, text: str) -> float: ...
