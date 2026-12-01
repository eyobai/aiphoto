"""Google Gemini native image generation ("Nano Banana 2.1", model `gemini-nano-banana-2.1`).

Uses the google-genai SDK: client.models.generate_content with response_modalities=["IMAGE"] and
ImageConfig(aspect_ratio, image_size). The image comes back as inline bytes in a response part.
Outputs carry Google's invisible SynthID watermark.
"""

from typing import Any

from ai_gateway.errors import ContentRejected, NotConfigured, ProviderError, ProviderTimeout
from ai_gateway.pricing import GEMINI_IMAGE_USD
from ai_gateway.types import ProviderImage, SceneRequest

_REFUSAL_REASONS = {
    "SAFETY",
    "PROHIBITED_CONTENT",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
    "BLOCKLIST",
    "SPII",
}


class GeminiSceneGenerator:
    name = "gemini"
    supported_aspect_ratios = ("1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9")

    def __init__(self, api_key: str, model: str, client: Any | None = None) -> None:
        if not api_key and client is None:
            raise NotConfigured(self.name, "GEMINI_API_KEY is not set")
        self.model = model
        self._api_key = api_key
        self._client = client

    def _get_client(self, timeout: float) -> Any:
        if self._client is not None:
            return self._client
        from google import genai
        from google.genai import types

        # Keep the client on the instance: google-genai closes its HTTP client when the Client
        # object is garbage-collected, which can happen mid-call if it is only a temporary.
        # The SDK timeout is in milliseconds.
        self._client = genai.Client(
            api_key=self._api_key,
            # v1beta, as in Google's image-generation examples (the SDK v3 default is "v1").
            http_options=types.HttpOptions(timeout=int(timeout * 1000), api_version="v1beta"),
        )
        return self._client

    def estimated_cost_usd(self, request: SceneRequest) -> float:
        return GEMINI_IMAGE_USD[request.size]

    def generate_scene(self, request: SceneRequest, *, aspect_ratio: str, timeout: float) -> ProviderImage:
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio=aspect_ratio, image_size=request.size),
            seed=request.seed or None,
        )
        try:
            response = self._get_client(timeout).models.generate_content(
                model=self.model, contents=[request.prompt], config=config
            )
        except errors.APIError as e:
            if e.code == 400 and "safety" in str(e).lower():
                raise ContentRejected(self.name, str(e)) from e
            if e.code in (408, 504):
                raise ProviderTimeout(self.name, str(e)) from e
            raise ProviderError(self.name, f"{e.code} {e.status}") from e
        except TimeoutError as e:
            raise ProviderTimeout(self.name, "timed out") from e
        except Exception as e:  # network errors from the HTTP client
            if "timeout" in type(e).__name__.lower():
                raise ProviderTimeout(self.name, "timed out") from e
            raise ProviderError(self.name, f"{type(e).__name__}: {e}") from e

        return self._parse(response, request)

    def _parse(self, response: Any, request: SceneRequest) -> ProviderImage:
        feedback = getattr(response, "prompt_feedback", None)
        if feedback is not None and getattr(feedback, "block_reason", None):
            raise ContentRejected(self.name, f"prompt blocked: {feedback.block_reason}")
        for candidate in response.candidates or []:
            for part in (candidate.content.parts if candidate.content else None) or []:
                blob = getattr(part, "inline_data", None)
                if blob is not None and blob.data and (blob.mime_type or "").startswith("image/"):
                    return ProviderImage(
                        data=blob.data,
                        mime_type=blob.mime_type,
                        model=self.model,
                        cost_usd=self.estimated_cost_usd(request),
                    )
            reason = str(getattr(candidate, "finish_reason", "") or "").split(".")[-1]
            if reason in _REFUSAL_REASONS:
                raise ContentRejected(self.name, f"finish_reason={reason}")
        raise ProviderError(self.name, "response contained no image")
