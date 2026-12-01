"""Scene prompts. The product is never sent to or drawn by the model: we ask for an empty scene
with room for a product, and composite the real cut-out on top afterwards.

Amharic preset names should be reviewed by a native speaker before launch.
"""

import re
import unicodedata
from dataclasses import dataclass

from ai_gateway.errors import InvalidInput

MAX_USER_PROMPT_CHARS = 300

SCENE_WRAPPER = (
    "Photorealistic background plate for a product photo. {scene}. "
    "The scene is completely empty: no products, no objects in the centre, no people, no hands, "
    "no text, no letters, no logos, no watermarks. Leave a clear, flat, empty surface in the lower "
    "middle of the frame where a product will be placed later. Camera at product height, slight "
    "downward angle, shallow depth of field with the background softly out of focus, soft natural light."
)


@dataclass(frozen=True)
class ScenePreset:
    slug: str
    name_en: str
    name_am: str
    scene: str


PRESETS: tuple[ScenePreset, ...] = (
    ScenePreset("studio-white", "White studio", "ነጭ ስቱዲዮ", "a seamless light grey and white studio sweep"),
    ScenePreset(
        "marble", "Marble", "እብነ በረድ", "a white marble countertop with a soft blurred bright interior behind"
    ),
    ScenePreset(
        "wood-table",
        "Wooden table",
        "የእንጨት ጠረጴዛ",
        "a warm natural wooden table top, cosy cafe softly blurred behind",
    ),
    ScenePreset(
        "coffee-ceremony",
        "Coffee ceremony",
        "የቡና ሥነ ሥርዓት",
        "a traditional Ethiopian coffee ceremony setting with fresh green grass on the floor, "
        "a woven mesob basket and clay jebena far in the blurred background, warm afternoon light",
    ),
    ScenePreset(
        "habesha-fabric",
        "Habesha fabric",
        "የሀበሻ ጨርቅ",
        "white Ethiopian cotton fabric with a colourful tibeb woven border draped on a table",
    ),
    ScenePreset(
        "kitchen", "Kitchen", "ወጥ ቤት", "a clean modern kitchen counter, kitchen softly blurred behind"
    ),
    ScenePreset("living-room", "Living room", "ሳሎን", "a low coffee table in a bright modern living room"),
    ScenePreset(
        "outdoor-nature", "Nature", "ተፈጥሮ", "a flat stone in a sunny green garden, leaves blurred behind"
    ),
    ScenePreset(
        "beauty-pastel",
        "Pastel beauty",
        "ፓስቴል",
        "a pastel pink podium with soft shadows, beauty product style",
    ),
    ScenePreset(
        "meskel-flowers",
        "Meskel flowers",
        "የመስቀል አበባ",
        "a table surrounded by yellow Adey Abeba (Meskel daisy) flowers, festive warm light",
    ),
    ScenePreset(
        "night-city",
        "City at night",
        "ከተማ በምሽት",
        "a dark glossy surface with blurred city lights bokeh behind",
    ),
)

PRESETS_BY_SLUG = {p.slug: p for p in PRESETS}

_CONTROL = re.compile(r"[\u0000-\u001f\u007f-\u009f]")


def clean_user_prompt(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _CONTROL.sub(" ", text)
    text = " ".join(text.split())
    if not text:
        raise InvalidInput("prompt is empty")
    if len(text) > MAX_USER_PROMPT_CHARS:
        raise InvalidInput(f"prompt longer than {MAX_USER_PROMPT_CHARS} characters")
    return text


def build_scene_prompt(*, preset: str | None = None, user_prompt: str | None = None) -> str:
    """Preset, free text, or both (free text refines the preset)."""
    parts: list[str] = []
    if preset:
        p = PRESETS_BY_SLUG.get(preset)
        if p is None:
            raise InvalidInput(f"unknown preset {preset!r}")
        parts.append(p.scene)
    if user_prompt:
        parts.append(clean_user_prompt(user_prompt))
    if not parts:
        raise InvalidInput("give a preset or a prompt")
    return SCENE_WRAPPER.format(scene=", ".join(parts))
