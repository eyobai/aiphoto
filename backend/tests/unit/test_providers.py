"""Provider adapters against fake SDK clients: the requests we build and how we read responses/errors.

Real-API checks live in cli/smoke_providers.py (needs keys and network).
"""

import base64
import io
from typing import Any

import pytest
from google.genai import errors as genai_errors
from google.genai import types
from PIL import Image

from ai_gateway.errors import ContentRejected, NotConfigured, ProviderError
from ai_gateway.providers.fal_kontext import FalKontextSceneGenerator
from ai_gateway.providers.gemini import GeminiSceneGenerator
from ai_gateway.providers.replicate_birefnet import ReplicateBiRefNetRemover
from ai_gateway.types import SceneRequest


def png(w: int = 8, h: int = 8) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "blue").save(buf, "PNG")
    return buf.getvalue()


REQ = SceneRequest(prompt="a marble table", aspect_ratio="4:5", size="1K", seed=7)


# ------------------------------------------------------------------------------ Gemini


class FakeGenai:
    def __init__(self, response: Any = None, exc: Exception | None = None) -> None:
        self.response, self.exc, self.calls = response, exc, []
        self.models = self

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.response


def gemini_response(
    parts: list[types.Part], finish_reason: str | None = None
) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(content=types.Content(role="model", parts=parts), finish_reason=finish_reason)
        ]
    )


def test_gemini_request_and_image_parsing() -> None:
    data = png()
    fake = FakeGenai(gemini_response([types.Part(inline_data=types.Blob(data=data, mime_type="image/png"))]))
    gen = GeminiSceneGenerator("", "gemini-nano-banana-2.1", client=fake)

    out = gen.generate_scene(REQ, aspect_ratio="4:5", timeout=30)

    assert out.data == data and out.model == "gemini-nano-banana-2.1"
    assert out.cost_usd == pytest.approx(0.045)
    call = fake.calls[0]
    assert call["model"] == "gemini-nano-banana-2.1"
    assert call["contents"] == ["a marble table"]
    cfg = call["config"]
    assert cfg.response_modalities == ["IMAGE"]
    assert (cfg.image_config.aspect_ratio, cfg.image_config.image_size, cfg.seed) == ("4:5", "1K", 7)


def test_gemini_skips_text_parts() -> None:
    data = png()
    fake = FakeGenai(
        gemini_response(
            [
                types.Part(text="Here you go"),
                types.Part(inline_data=types.Blob(data=data, mime_type="image/jpeg")),
            ]
        )
    )
    assert (
        GeminiSceneGenerator("", "m", client=fake).generate_scene(REQ, aspect_ratio="4:5", timeout=5).data
        == data
    )


def test_gemini_safety_finish_reason_is_a_rejection() -> None:
    fake = FakeGenai(gemini_response([], finish_reason="IMAGE_SAFETY"))
    with pytest.raises(ContentRejected):
        GeminiSceneGenerator("", "m", client=fake).generate_scene(REQ, aspect_ratio="1:1", timeout=5)


def test_gemini_blocked_prompt_is_a_rejection() -> None:
    resp = types.GenerateContentResponse(
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason="SAFETY"), candidates=[]
    )
    with pytest.raises(ContentRejected):
        GeminiSceneGenerator("", "m", client=FakeGenai(resp)).generate_scene(
            REQ, aspect_ratio="1:1", timeout=5
        )


def test_gemini_text_only_answer_is_an_error() -> None:
    fake = FakeGenai(gemini_response([types.Part(text="I can't draw that")], finish_reason="STOP"))
    with pytest.raises(ProviderError, match="no image"):
        GeminiSceneGenerator("", "m", client=fake).generate_scene(REQ, aspect_ratio="1:1", timeout=5)


def test_gemini_server_error_is_a_provider_error() -> None:
    exc = genai_errors.ServerError(
        503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}}
    )
    with pytest.raises(ProviderError) as info:
        GeminiSceneGenerator("", "m", client=FakeGenai(exc=exc)).generate_scene(
            REQ, aspect_ratio="1:1", timeout=5
        )
    assert not isinstance(info.value, ContentRejected)


def test_gemini_needs_a_key() -> None:
    with pytest.raises(NotConfigured):
        GeminiSceneGenerator("", "m")


# ------------------------------------------------------------------------------- fal


class FakeFal:
    def __init__(self, result: Any = None, exc: Exception | None = None) -> None:
        self.result, self.exc, self.calls = result, exc, []

    def run(self, application: str, arguments: dict, *, timeout: float) -> Any:
        self.calls.append((application, arguments, timeout))
        if self.exc:
            raise self.exc
        return self.result


def data_url(b: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(b).decode()


def test_fal_request_and_parsing() -> None:
    data = png()
    fake = FakeFal({"images": [{"url": data_url(data), "content_type": "image/png"}], "seed": 7})
    gen = FalKontextSceneGenerator("", "fal-ai/flux-pro/kontext/text-to-image", client=fake)

    out = gen.generate_scene(REQ, aspect_ratio="3:4", timeout=40)

    assert out.data == data and out.cost_usd == pytest.approx(0.04)
    app, args, timeout = fake.calls[0]
    assert app == "fal-ai/flux-pro/kontext/text-to-image" and timeout == 40
    assert args == {
        "prompt": "a marble table",
        "aspect_ratio": "3:4",
        "num_images": 1,
        "output_format": "png",
        "safety_tolerance": "2",
        "seed": 7,
    }


def test_fal_has_no_4_5_so_gateway_must_crop() -> None:
    assert "4:5" not in FalKontextSceneGenerator.supported_aspect_ratios


def test_fal_nsfw_flag_is_a_rejection() -> None:
    fake = FakeFal({"images": [{"url": data_url(png())}], "has_nsfw_concepts": [True]})
    with pytest.raises(ContentRejected):
        FalKontextSceneGenerator("", "e", client=fake).generate_scene(REQ, aspect_ratio="1:1", timeout=5)


def test_fal_errors_and_empty_results() -> None:
    with pytest.raises(ProviderError):
        FalKontextSceneGenerator("", "e", client=FakeFal(exc=RuntimeError("boom"))).generate_scene(
            REQ, aspect_ratio="1:1", timeout=5
        )
    with pytest.raises(ProviderError, match="no image"):
        FalKontextSceneGenerator("", "e", client=FakeFal({"images": []})).generate_scene(
            REQ, aspect_ratio="1:1", timeout=5
        )


# ------------------------------------------------------------------------- Replicate


class FakeFileOutput:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def read(self) -> bytes:
        return self.data


class FakeReplicate:
    def __init__(self, output: Any) -> None:
        self.output, self.calls = output, []

    def run(self, ref: str, input: dict, **params: Any) -> Any:
        self.calls.append((ref, input, params))
        return self.output


def test_replicate_request_and_parsing() -> None:
    cut = png()
    fake = FakeReplicate(FakeFileOutput(cut))
    remover = ReplicateBiRefNetRemover("", "abc123", client=fake)

    out = remover.remove_background(png(), "image/jpeg", timeout=30)

    assert out.data == cut and out.model == "sprited/birefnet:abc123"
    ref, inp, params = fake.calls[0]
    assert ref == "sprited/birefnet:abc123"
    assert inp["variant"] == "general" and inp["output_format"] == "mask"
    assert inp["image"].name == "input.jpeg"
    assert params == {"wait": 30}


def test_replicate_list_output_and_empty_output() -> None:
    cut = png()
    assert (
        ReplicateBiRefNetRemover("", "v", client=FakeReplicate([FakeFileOutput(cut)]))
        .remove_background(png(), "image/png", timeout=5)
        .data
        == cut
    )
    with pytest.raises(ProviderError):
        ReplicateBiRefNetRemover("", "v", client=FakeReplicate([])).remove_background(
            png(), "image/png", timeout=5
        )


def test_replicate_needs_a_pinned_version() -> None:
    with pytest.raises(NotConfigured):
        ReplicateBiRefNetRemover("token", "")
