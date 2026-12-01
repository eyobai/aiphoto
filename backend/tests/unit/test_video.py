"""Video ads: storyboard rules, AI director repair/fallback, motion, audio, and the rendered MP4."""

import io
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from ai_gateway.providers.mock import MockSpeechGenerator
from app.video import audio
from app.video.director import Brief, build_prompt, format_price, parse_angles, rule_angles
from app.video.render import FPS, VideoInputs, VideoRenderer, pose
from app.video.storyboard import END_CARD_SECONDS, MIN_SHOT_SECONDS, Storyboard

GRADIENT = {"type": "linear", "colors": ["#FFE27A", "#F7B801"]}


def board(**kw) -> Storyboard:
    base = {
        "aspect": "9:16",
        "duration": 8,
        "background": GRADIENT,
        "shots": [{"seconds": 1}, {"seconds": 3}],
    }
    return Storyboard.model_validate({**base, **kw})


def product(color=(30, 90, 200)) -> Image.Image:
    arr = np.zeros((400, 200, 4), np.uint8)
    arr[40:360, 60:140] = (*color, 255)
    return Image.fromarray(arr, "RGBA")


# ---------------------------------------------------------------------------- storyboard


def test_shots_are_scaled_to_fill_the_duration_exactly() -> None:
    sb = board()
    assert sum(s.seconds for s in sb.shots) == pytest.approx(8 - END_CARD_SECONDS, abs=0.01)
    assert sb.shots[1].seconds > sb.shots[0].seconds  # proportions kept
    no_card = board(end_card={"enabled": False}, duration=5)
    assert sum(s.seconds for s in no_card.shots) == pytest.approx(5, abs=0.01)


def test_short_shots_are_raised_to_the_minimum() -> None:
    sb = board(duration=5, shots=[{"seconds": 0.5}, {"seconds": 9}])
    assert min(s.seconds for s in sb.shots) >= MIN_SHOT_SECONDS - 1e-6
    assert sum(s.seconds for s in sb.shots) == pytest.approx(5 - END_CARD_SECONDS, abs=0.01)


@pytest.mark.parametrize(
    "bad",
    [
        {"duration": 7},
        {"aspect": "3:2"},
        {"shots": []},
        {"duration": 5, "shots": [{}, {}, {}, {}]},  # 4 shots do not fit in 5 s with an end card
        {"accent": "green"},
        {"shots": [{"motion": "explode"}]},
        {"shots": [{"headline": "x" * 61}]},
        {"voiceover": {"text": ""}},
    ],
)
def test_storyboard_rejects_bad_input(bad: dict) -> None:
    with pytest.raises(ValidationError):
        board(**bad)


def test_credits_needed() -> None:
    assert board().credits_needed(1, 1) == 0
    scene = {"type": "scene", "preset": "marble", "seed": 1}
    assert board(background=scene, voiceover={"text": "ሰላም"}).credits_needed(1, 1) == 2


# ------------------------------------------------------------------------------- director


def test_rule_angles_are_complete_in_both_languages() -> None:
    for lang in ("am", "en"):
        angles = rule_angles(Brief(product="Bag", price="2500", language=lang, photo_count=3, duration=10))
        assert [a.key for a in angles] == ["showcase", "offer", "story"]
        for a in angles:
            sb = a.storyboard
            assert sb.end_card.price == ("2,500 ብር" if lang == "am" else "2,500 Birr")
            assert all(s.photo < 3 for s in sb.shots)
            assert sb.voiceover is not None and len(sb.voiceover.text) <= (10 - 0.8) * (
                7 if lang == "am" else 14
            )
            assert a.title["am"] and a.title["en"]


def test_llm_answer_is_repaired_not_trusted() -> None:
    brief = Brief(photo_count=2, duration=5, language="am", use_ai_background=True)
    answer = {
        "angles": [
            {"key": "showcase", "title_en": "Show", "title_am": "ማሳያ", "scene": "not-a-preset",
             "shots": [{"photo": 7, "motion": "explode", "seconds": "abc", "headline": "ሀ" * 80},
                       {"photo": 1}, {"photo": 0}, {"photo": 1}, {"photo": 0}],
             "voiceover": "አንደኛ። " * 40},
            {"key": "offer", "shots": []},  # unusable: skipped
            {"key": "bogus", "shots": [{}]},  # unknown key: skipped
            {"key": "showcase", "shots": [{}]},  # duplicate: skipped
        ]
    }  # fmt: skip
    angles = parse_angles(answer, brief)
    assert [a.key for a in angles] == ["showcase"]
    sb = angles[0].storyboard
    assert len(sb.shots) == 2  # 5 s fits at most 2 shots with the end card
    assert sb.shots[0].photo == 1 and sb.shots[0].motion in (
        "push_in",
        "pull_out",
        "pan_left",
        "pan_right",
        "rise",
        "spin_in",
        "float",
    )
    assert len(sb.shots[0].headline) <= 32
    assert sb.background.type == "scene" and sb.background.preset == "night-city"  # vibe default
    assert len(sb.voiceover.text) <= (5 - 0.8) * 7 and sb.voiceover.text.endswith("።")


def test_prompt_mentions_the_rules_the_parser_enforces() -> None:
    prompt = build_prompt(Brief(product="ጫማ", price="1200", language="am", duration=8, photo_count=3))
    assert "Amharic" in prompt and "1,200 ብር" in prompt and "0..2" in prompt and "push_in" in prompt


@pytest.mark.parametrize(
    ("raw", "lang", "out"),
    [("1500", "am", "1,500 ብር"), ("2,500 ብር", "am", "2,500 ብር"), ("99", "en", "99 Birr"), ("", "am", "")],
)
def test_format_price(raw: str, lang: str, out: str) -> None:
    assert format_price(raw, lang) == out


# --------------------------------------------------------------------------------- motion


@pytest.mark.parametrize(
    "motion", ["push_in", "pull_out", "pan_left", "pan_right", "rise", "spin_in", "float"]
)
def test_motions_stay_on_screen_and_fade(motion: str) -> None:
    for t in np.linspace(0, 3, 31):
        p = pose(motion, float(t), 3.0)
        assert 0.7 <= p.scale <= 1.2 and abs(p.dx) <= 0.2 and abs(p.dy) <= 0.2 and abs(p.rotation) <= 15
    assert pose(motion, 0, 3).alpha == 0  # fades in
    assert pose(motion, 1.5, 3).alpha == 1
    assert pose(motion, 3, 3).alpha == 0  # and out


# ---------------------------------------------------------------------------------- audio


def test_mix_ducks_music_under_the_voice_and_fits_the_length() -> None:
    music = audio.music("upbeat", 5.0)
    voice = audio.read_wav(MockSpeechGenerator().synthesize("x" * 14, voice="Kore", timeout=5).data)
    wav = audio.mix(5.0, music, voice, voice_start=1.0)
    with wave.open(io.BytesIO(wav)) as w:
        assert (w.getnchannels(), w.getframerate()) == (2, audio.SR)
        assert w.getnframes() == 5 * audio.SR
    assert audio.mix(3.0, None, None)  # silent is fine


def test_long_voice_is_sped_up_or_cut() -> None:
    data = MockSpeechGenerator().synthesize("x" * 70, voice="Kore", timeout=5).data  # 5 s
    assert len(audio.fit_voice(data, 4.5)) / audio.SR == pytest.approx(4.5, abs=0.1)  # sped up 1.11x
    assert len(audio.fit_voice(data, 2.0)) / audio.SR == pytest.approx(2.0, abs=0.01)  # too long: cut


@pytest.mark.parametrize("style", ["upbeat", "calm", "festive"])
def test_procedural_music_is_audible_and_not_clipped(style: str) -> None:
    m = audio.music(style, 4.0)
    assert m.shape == (4 * audio.SR, 2)
    assert 0.3 < np.abs(m).max() <= 0.81


# -------------------------------------------------------------------------------- render


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
         "-of", "json", str(path)], capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    return json.loads(out)


@pytest.mark.parametrize(("aspect", "size"), [("9:16", (720, 1280)), ("16:9", (1280, 720))])
def test_render_writes_a_playable_mp4(tmp_path: Path, aspect: str, size: tuple[int, int]) -> None:
    sb = board(aspect=aspect, duration=5, shots=[{"headline": "ቅናሽ 20%", "subline": "ዛሬ ብቻ"}], end_card={"price": "1,500 ብር", "cta": "ይዘዙ"},
               voiceover={"text": "ሰላም ውድ ደንበኞች"})  # fmt: skip
    voice = MockSpeechGenerator().synthesize("ሰላም ውድ ደንበኞች", voice="Kore", timeout=5).data
    out = tmp_path / "v.mp4"
    poster = VideoRenderer(VideoInputs(sb, [product()], voice_wav=voice, watermark="AI Photo")).render(out)
    info = probe(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["codec_name"], video["width"], video["height"], video["r_frame_rate"]) == (
        "h264",
        *size,
        f"{FPS}/1",
    )
    assert any(s["codec_type"] == "audio" and s["codec_name"] == "aac" for s in info["streams"])
    assert float(info["format"]["duration"]) == pytest.approx(5, abs=0.1)
    assert out.stat().st_size < 1_500_000
    assert Image.open(io.BytesIO(poster)).size == size


def test_product_pixels_are_unchanged_in_a_frame() -> None:
    """At a still moment (float motion at scale 1, background zoom aside) the product's interior colour is exact."""
    sb = board(
        duration=5, end_card={"enabled": False}, shots=[{"motion": "push_in", "seconds": 5}], music="none"
    )
    r = VideoRenderer(VideoInputs(sb, [product((30, 90, 200))]))
    frame = (np.clip(r.frame(2.5), 0, 1) * 255 + 0.5).astype(np.uint8)
    blue = (np.abs(frame.astype(int) - (30, 90, 200)).sum(axis=2) <= 3).sum()
    assert blue > 5000  # a solid area of the exact product colour, not a blend


def test_scene_background_must_be_generated_first() -> None:
    sb = board(background={"type": "scene", "preset": "marble", "seed": 1})
    with pytest.raises(ValueError, match="scene"):
        VideoRenderer(VideoInputs(sb, [product()]))
