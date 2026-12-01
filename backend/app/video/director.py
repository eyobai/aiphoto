"""The "AI director": turns a seller's quick answers into three ready-to-edit storyboards.

The LLM only writes the plan (shots, text, voice-over script). Everything it returns is validated and repaired
(lengths, photo indexes, shot counts); if the model fails or answers nonsense, built-in rules produce
the angles so the seller is never stuck.
"""

import logging
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from ai_gateway.errors import GatewayError
from ai_gateway.gateway import AiGateway
from ai_gateway.prompts import PRESETS
from app.video.storyboard import END_CARD_SECONDS, MIN_SHOT_SECONDS, MOTIONS, Storyboard

log = logging.getLogger(__name__)

Vibe = Literal["energetic", "calm", "luxury", "festive"]
AngleKey = Literal["showcase", "offer", "story"]
# Speaking speed measured with Gemini TTS: ~7 Ge'ez characters or ~14 Latin characters per second.
CHARS_PER_SECOND = {"am": 7.0, "en": 14.0}
SCENE_FOR_VIBE = {
    "energetic": "night-city",
    "calm": "wood-table",
    "luxury": "marble",
    "festive": "meskel-flowers",
}
GRADIENT_FOR_VIBE = {
    "energetic": ("#FF6A3D", "#7B2FF7"),
    "calm": ("#F5F0E8", "#DCEFE6"),
    "luxury": ("#2B2B2B", "#0D0D0D"),
    "festive": ("#FFE27A", "#F7B801"),
}


class Brief(BaseModel):
    product: str = Field(default="", max_length=120)  # what it is, in the seller's words
    audience: str = Field(default="", max_length=120)
    vibe: Vibe = "energetic"
    offer: str = Field(
        default="", max_length=120
    )  # "20% off this week", "new stock", "free delivery in Addis"
    price: str = Field(default="", max_length=40)
    language: Literal["am", "en"] = "am"
    aspect: Literal["9:16", "16:9", "1:1", "4:5"] = "9:16"
    duration: Literal[5, 8, 10] = 8
    photo_count: int = Field(default=1, ge=1, le=6)
    use_ai_background: bool = True
    voiceover: bool = True
    accent: str | None = None  # default: the brand kit's main colour, else green


class Angle(BaseModel):
    key: AngleKey
    title: dict[str, str]
    why: str = ""
    storyboard: Storyboard


def max_shots(duration: int) -> int:
    return max(1, min(4, int((duration - END_CARD_SECONDS) // MIN_SHOT_SECONDS)))


def format_price(price: str, language: str) -> str:
    p = price.strip()
    if not p:
        return ""
    digits = re.sub(r"[^\d]", "", p)
    if digits and digits == p.replace(",", "").replace(" ", ""):
        p = f"{int(digits):,}"
    unit = "ብር" if language == "am" else "Birr"
    return p if ("ብር" in p or "birr" in p.lower() or "etb" in p.lower()) else f"{p} {unit}"


# ------------------------------------------------------------------------------- prompt


def build_prompt(b: Brief) -> str:
    lang = "Amharic (Ge'ez script)" if b.language == "am" else "English"
    voice_chars = int((b.duration - 0.8) * CHARS_PER_SECOND[b.language])
    scenes = ", ".join(p.slug for p in PRESETS)
    return f"""You are the creative director of short product video ads for small online shops in Ethiopia
(Telegram, TikTok, Instagram, Facebook). Write three different ad plans for this product.

Product: {b.product or "(not described)"}
Audience: {b.audience or "general shoppers"}
Vibe: {b.vibe}
Offer: {b.offer or "(none)"}
Price: {format_price(b.price, b.language) or "(not shown)"}
Video: {b.duration} seconds, aspect {b.aspect}.
Photos: {b.photo_count} product photo(s), numbered 0..{b.photo_count - 1}.

The product photo itself is shown as-is; you only plan camera motion and on-screen text. Return JSON:
{{"angles": [{{
  "key": "showcase" | "offer" | "story",
  "title_en": short English name of the idea, "title_am": the same in Amharic,
  "why": one sentence in English on why it works,
  "shots": [{{"photo": photo number, "motion": one of {list(MOTIONS)},
              "seconds": number, "headline": max 32 characters, "subline": max 48 characters or "",
              "text_position": "top" | "bottom"}}],
  "voiceover": the narration, at most {voice_chars} characters, or "",
  "scene": one of [{scenes}]
}}]}}

Rules: exactly three angles with keys showcase, offer and story. 1 to {max_shots(b.duration)} shots each.
All headlines, sublines and narration in {lang}; natural, short, persuasive, no hashtags, no emojis.
Write prices and numbers in the narration as words so they are read correctly.
Use every photo at least once when there is enough time. Vary the motions."""


# ------------------------------------------------------------------------------ repair


def _clip(text: object, limit: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _voice(text: object, b: Brief) -> str:
    """Keep the narration speakable within the video: cut at a sentence end if it is too long."""
    s = " ".join(str(text or "").split())
    limit = int((b.duration - 0.8) * CHARS_PER_SECOND[b.language])
    if len(s) <= limit:
        return s
    cut = max((m.end() for m in re.finditer(r"[.!?።፧!]", s[:limit])), default=0)
    return s[:cut].strip() if cut else s[:limit].rsplit(" ", 1)[0].strip()


def _background(b: Brief, scene: object) -> dict:
    if b.use_ai_background:
        slug = (
            scene
            if isinstance(scene, str) and any(p.slug == scene for p in PRESETS)
            else SCENE_FOR_VIBE[b.vibe]
        )
        return {"type": "scene", "preset": slug, "seed": uuid.uuid4().int % 2**31}
    a, c = GRADIENT_FOR_VIBE[b.vibe]
    return {"type": "linear", "colors": [a, c], "angle": 90}


def _storyboard(b: Brief, shots: list[dict], voice: str, scene: object) -> Storyboard:
    fixed = []
    for s in shots[: max_shots(b.duration)]:
        motion = s.get("motion") if s.get("motion") in MOTIONS else MOTIONS[len(fixed) % len(MOTIONS)]
        try:
            photo = int(s.get("photo", 0)) % b.photo_count
        except (TypeError, ValueError):
            photo = 0
        try:
            seconds = float(s.get("seconds", 2.5))
        except (TypeError, ValueError):
            seconds = 2.5
        fixed.append(
            {
                "photo": photo,
                "motion": motion,
                "seconds": min(10.0, max(0.5, seconds)),
                "headline": _clip(s.get("headline"), 32),
                "subline": _clip(s.get("subline"), 48),
                "text_position": "bottom" if s.get("text_position") == "bottom" else "top",
            }
        )
    voice_text = _voice(voice, b) if b.voiceover else ""
    return Storyboard.model_validate(
        {
            "aspect": b.aspect,
            "duration": b.duration,
            "background": _background(b, scene),
            "shots": fixed or [{"photo": 0}],
            "end_card": {
                "enabled": True,
                "price": format_price(b.price, b.language),
                "cta": "አሁኑኑ ይዘዙ" if b.language == "am" else "Order now",
            },
            "voiceover": {"text": voice_text, "language": b.language} if voice_text else None,
            "music": {"energetic": "upbeat", "calm": "calm", "luxury": "calm", "festive": "festive"}[b.vibe],
            "accent": b.accent or "#0E7C5A",
        }
    )


def parse_angles(answer: dict, b: Brief) -> list[Angle]:
    """Turn an LLM answer into validated angles; anything unusable is skipped."""
    out: list[Angle] = []
    seen: set[str] = set()
    for raw in answer.get("angles") or []:
        if (
            not isinstance(raw, dict)
            or raw.get("key") not in ("showcase", "offer", "story")
            or raw["key"] in seen
        ):
            continue
        shots = [s for s in raw.get("shots") or [] if isinstance(s, dict)]
        if not shots:
            continue
        try:
            board = _storyboard(b, shots, raw.get("voiceover", ""), raw.get("scene"))
        except (ValidationError, ValueError) as e:
            log.info("director angle %s rejected: %s", raw.get("key"), e)
            continue
        seen.add(raw["key"])
        title = {
            "en": _clip(raw.get("title_en"), 40) or raw["key"].title(),
            "am": _clip(raw.get("title_am"), 40),
        }
        out.append(Angle(key=raw["key"], title=title, why=_clip(raw.get("why"), 160), storyboard=board))
    return out


# ------------------------------------------------------------------------------- rules

PHRASES = {
    "am": {
        "showcase": (["{product}", "ጥራት ያለው", "ለእርስዎ የተመረጠ"], ["አሁኑኑ ይዘዙ"]),
        "offer": (["{offer}", "አያምልጥዎ!", "ዛሬውኑ ይዘዙ"], ["ዛሬውኑ ይዘዙ"]),
        "story": (["አዲስ ዕቃ ገብቷል", "{product}", "የሚወዱት ምርጫ"], ["በቴሌግራም ይዘዙ"]),
        "voice": {
            "showcase": "{product} አሁን በሱቃችን። ጥራቱን ይዩ፤ ዛሬውኑ ይዘዙ።",
            "offer": "{offer}! ይህ ዕድል አያምልጥዎ። አሁኑኑ ይዘዙ።",
            "story": "አዲስ ዕቃ ገብቷል! {product} — ለእርስዎ የተመረጠ። ዛሬ ያግኙት።",
        },
        "titles": {"showcase": "ምርቱን ማሳያ", "offer": "የቅናሽ ማስታወቂያ", "story": "አዲስ ዕቃ ታሪክ"},
        "product": "ይህ ምርት",
        "offer_default": "ልዩ ቅናሽ",
    },
    "en": {
        "showcase": (["{product}", "Quality you can see", "Made for you"], ["Order now"]),
        "offer": (["{offer}", "Don't miss it", "Today only"], ["Order today"]),
        "story": (["Just arrived", "{product}", "Your new favourite"], ["Order on Telegram"]),
        "voice": {
            "showcase": "Meet {product}. See the quality for yourself, and order today.",
            "offer": "{offer}! Don't miss this deal. Order now.",
            "story": "Just arrived: {product}. Picked for you. Get yours today.",
        },
        "titles": {"showcase": "Product showcase", "offer": "Offer ad", "story": "New arrival story"},
        "product": "this product",
        "offer_default": "Special offer",
    },
}
RULE_MOTIONS = {
    "showcase": ["push_in", "spin_in", "float", "pan_left"],
    "offer": ["spin_in", "push_in", "rise", "pan_right"],
    "story": ["rise", "pan_left", "push_in", "float"],
}


def rule_angles(b: Brief) -> list[Angle]:
    words = PHRASES[b.language]
    values = {
        "product": b.product.strip() or words["product"],
        "offer": b.offer.strip() or words["offer_default"],
    }
    n = max_shots(b.duration)
    angles = []
    for key in ("showcase", "offer", "story"):
        heads, subs = words[key]
        count = min(n, max(b.photo_count, 2 if b.duration >= 8 else 1))
        shots = [
            {
                "photo": i % b.photo_count,
                "motion": RULE_MOTIONS[key][i % 4],
                "seconds": 2.5,
                "headline": heads[i % len(heads)].format(**values),
                "subline": subs[0] if i == count - 1 else "",
                "text_position": "top" if i % 2 == 0 else "bottom",
            }
            for i in range(count)
        ]
        voice = words["voice"][key].format(**values)
        board = _storyboard(b, shots, voice, None)
        angles.append(
            Angle(
                key=key,
                title={"en": PHRASES["en"]["titles"][key], "am": PHRASES["am"]["titles"][key]},
                storyboard=board,
            )
        )
    return angles


def direct(gateway: AiGateway, user_id: uuid.UUID, brief: Brief) -> tuple[list[Angle], str]:
    """Three angles from the LLM, completed by rules if it gives fewer (or fails). -> (angles, source)."""
    try:
        answer = gateway.generate_json(user_id=user_id, prompt=build_prompt(brief))
        angles = parse_angles(answer, brief)
    except GatewayError as e:
        log.warning("director fell back to rules: %s", e)
        angles = []
    source = "ai" if len(angles) == 3 else ("mixed" if angles else "rules")
    if len(angles) < 3:
        have = {a.key for a in angles}
        angles += [a for a in rule_angles(brief) if a.key not in have]
    order = {"showcase": 0, "offer": 1, "story": 2}
    return sorted(angles, key=lambda a: order[a.key]), source
