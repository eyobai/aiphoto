"""A video ad as data: what the AI director proposes, what the seller edits, what the renderer draws.

The product is never generated: each shot shows one of the seller's cut-outs with programmed camera motion
over one background (a colour/gradient, or a single AI scene), so the product's pixels are exact in
every frame.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.document import HEX, LinearBackground, RadialBackground, SceneBackground, SolidBackground

Motion = Literal["push_in", "pull_out", "pan_left", "pan_right", "rise", "spin_in", "float"]
MOTIONS: tuple[Motion, ...] = ("push_in", "pull_out", "pan_left", "pan_right", "rise", "spin_in", "float")
Aspect = Literal["9:16", "16:9", "1:1", "4:5"]
Duration = Literal[5, 8, 10]
Music = Literal["none", "upbeat", "calm", "festive"]
END_CARD_SECONDS = 1.6
MIN_SHOT_SECONDS = 1.2

# Output sizes: 720p keeps files small (2-4 MB) for slow connections; social apps re-encode to it anyway.
SIZES: dict[str, tuple[int, int]] = {
    "9:16": (720, 1280),
    "16:9": (1280, 720),
    "1:1": (720, 720),
    "4:5": (720, 900),
}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Shot(_Model):
    photo: int = Field(default=0, ge=0, le=5)  # index into the job's photos
    motion: Motion = "push_in"
    seconds: float = Field(default=2.5, ge=0.5, le=10)
    headline: str = Field(default="", max_length=60)
    subline: str = Field(default="", max_length=80)
    text_position: Literal["top", "bottom"] = "top"


class VoiceOver(_Model):
    text: str = Field(min_length=1, max_length=300)
    voice: Literal["female", "male"] = "female"
    language: Literal["am", "en"] = "am"


class EndCard(_Model):
    enabled: bool = True
    price: str = Field(default="", max_length=40)  # shown big on the end card, e.g. "2,500 ብር"
    cta: str = Field(default="", max_length=40)  # call to action, e.g. "አሁኑኑ ይዘዙ"


Background = SolidBackground | LinearBackground | RadialBackground | SceneBackground


class Storyboard(_Model):
    aspect: Aspect = "9:16"
    duration: Duration = 8
    background: Background = Field(discriminator="type")
    shots: list[Shot] = Field(min_length=1, max_length=4)
    end_card: EndCard = EndCard()
    voiceover: VoiceOver | None = None
    music: Music = "upbeat"
    accent: str = "#0E7C5A"  # colour of text pills and the end card

    @field_validator("accent")
    @classmethod
    def _accent(cls, v: str) -> str:
        if not HEX.match(v):
            raise ValueError("accent must be #RRGGBB")
        return v.upper()

    @model_validator(mode="after")
    def _fit_shots_to_duration(self) -> "Storyboard":
        """Shot lengths are suggestions: scale them so the shots (plus end card) fill the duration exactly."""
        available = self.duration - (END_CARD_SECONDS if self.end_card.enabled else 0)
        if len(self.shots) * MIN_SHOT_SECONDS > available:
            raise ValueError(
                f"too many shots for {self.duration} s (at most {int(available // MIN_SHOT_SECONDS)})"
            )
        total = sum(s.seconds for s in self.shots)
        scaled = [max(MIN_SHOT_SECONDS, s.seconds * available / total) for s in self.shots]
        # Re-balance after the minimum so the sum is exact.
        excess = sum(scaled) - available
        if excess > 1e-9:
            flexible = [i for i, v in enumerate(scaled) if v > MIN_SHOT_SECONDS]
            for i in flexible:
                scaled[i] -= (
                    excess
                    * (scaled[i] - MIN_SHOT_SECONDS)
                    / sum(scaled[j] - MIN_SHOT_SECONDS for j in flexible)
                )
        for shot, seconds in zip(self.shots, scaled, strict=True):
            shot.seconds = round(seconds, 3)
        return self

    @property
    def size(self) -> tuple[int, int]:
        return SIZES[self.aspect]

    def photos_used(self) -> set[int]:
        return {s.photo for s in self.shots}

    def credits_needed(self, per_scene: int, per_voice: int) -> int:
        return (per_scene if isinstance(self.background, SceneBackground) else 0) + (
            per_voice if self.voiceover else 0
        )
