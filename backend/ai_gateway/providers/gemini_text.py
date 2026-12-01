"""Gemini text models for small JSON tasks (video storyboards) and Gemini TTS for voice-overs."""

from typing import Any

from ai_gateway.audio import ensure_wav
from ai_gateway.errors import ContentRejected, NotConfigured, ProviderError, ProviderTimeout
from ai_gateway.pricing import GEMINI_TEXT_LITE_USD_PER_CALL, GEMINI_TTS_USD_PER_CHAR
from ai_gateway.types import ProviderImage


def _client(api_key: str, timeout: float) -> Any:
    from google import genai
    from google.genai import types

    # google-genai v3 defaults to the stable "v1" API, which lacks speech settings (speechConfig): speech
    # and the JSON-mode text calls use "v1beta", as Google's examples do.
    return genai.Client(
        api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout * 1000), api_version="v1beta")
    )


def _call(name: str, fn: Any) -> Any:
    from google.genai import errors

    try:
        return fn()
    except errors.APIError as e:
        if e.code in (408, 504):
            raise ProviderTimeout(name, str(e)) from e
        raise ProviderError(name, f"{e.code} {e.status}") from e
    except TimeoutError as e:
        raise ProviderTimeout(name, "timed out") from e
    except Exception as e:
        if "timeout" in type(e).__name__.lower():
            raise ProviderTimeout(name, "timed out") from e
        raise ProviderError(name, f"{type(e).__name__}: {e}") from e


def _first_part(name: str, response: Any) -> Any:
    feedback = getattr(response, "prompt_feedback", None)
    if feedback is not None and getattr(feedback, "block_reason", None):
        raise ContentRejected(name, f"blocked: {feedback.block_reason}")
    for candidate in response.candidates or []:
        for part in (candidate.content.parts if candidate.content else None) or []:
            return part
    raise ProviderError(name, "empty response")


class GeminiTextGenerator:
    name = "gemini_text"

    def __init__(self, api_key: str, model: str, client: Any | None = None) -> None:
        if not api_key and client is None:
            raise NotConfigured(self.name, "GEMINI_API_KEY is not set")
        self.model = model
        self._api_key = api_key
        self._client = client

    def estimated_cost_usd(self) -> float:
        return GEMINI_TEXT_LITE_USD_PER_CALL

    def generate_json(self, prompt: str, *, timeout: float) -> ProviderImage:
        from google.genai import types

        if self._client is None:
            self._client = _client(self._api_key, timeout)
        config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.9)
        response = _call(
            self.name,
            lambda: self._client.models.generate_content(model=self.model, contents=[prompt], config=config),
        )
        part = _first_part(self.name, response)
        if not getattr(part, "text", None):
            raise ProviderError(self.name, "no text in response")
        return ProviderImage(part.text.encode(), "application/json", self.model, self.estimated_cost_usd())


class GeminiSpeechGenerator:
    name = "gemini_tts"
    # Prebuilt Gemini voices: a warm female and a calm male default.
    voices = ("Kore", "Charon")

    def __init__(self, api_key: str, model: str, client: Any | None = None) -> None:
        if not api_key and client is None:
            raise NotConfigured(self.name, "GEMINI_API_KEY is not set")
        self.model = model
        self._api_key = api_key
        self._client = client

    def estimated_cost_usd(self, text: str) -> float:
        return round(len(text) * GEMINI_TTS_USD_PER_CHAR, 5)

    def synthesize(self, text: str, *, voice: str, timeout: float) -> ProviderImage:
        from google.genai import types

        if self._client is None:
            self._client = _client(self._api_key, timeout)
        config = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                )
            ),
        )
        response = _call(
            self.name,
            lambda: self._client.models.generate_content(model=self.model, contents=[text], config=config),
        )
        blob = getattr(_first_part(self.name, response), "inline_data", None)
        if blob is None or not blob.data:
            raise ProviderError(self.name, "no audio in response")
        return ProviderImage(ensure_wav(blob.data), "audio/wav", self.model, self.estimated_cost_usd(text))
