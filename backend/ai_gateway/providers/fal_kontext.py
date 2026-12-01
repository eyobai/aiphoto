"""FLUX.1 Kontext [pro] text-to-image on fal.ai (`fal-ai/flux-pro/kontext/text-to-image`).

Synchronous call through fal_client.SyncClient.run (POST https://fal.run/<endpoint>); the result has
`images[0].url`, which we download. No native 4:5, so the gateway asks for 3:4 and crops.
"""

from typing import Any

import httpx

from ai_gateway.errors import ContentRejected, NotConfigured, ProviderError, ProviderTimeout
from ai_gateway.pricing import FAL_KONTEXT_PRO_USD
from ai_gateway.types import ProviderImage, SceneRequest


class FalKontextSceneGenerator:
    name = "fal_kontext"
    supported_aspect_ratios = ("21:9", "16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "9:21")

    def __init__(
        self, api_key: str, endpoint: str, client: Any | None = None, http: httpx.Client | None = None
    ):
        if not api_key and client is None:
            raise NotConfigured(self.name, "FAL_KEY is not set")
        self.model = endpoint
        self._api_key = api_key
        self._client = client
        self._http = http

    def estimated_cost_usd(self, request: SceneRequest) -> float:
        return FAL_KONTEXT_PRO_USD

    def _get_client(self, timeout: float) -> Any:
        if self._client is not None:
            return self._client
        import fal_client

        return fal_client.SyncClient(key=self._api_key, default_timeout=timeout)

    def generate_scene(self, request: SceneRequest, *, aspect_ratio: str, timeout: float) -> ProviderImage:
        arguments: dict[str, Any] = {
            "prompt": request.prompt,
            "aspect_ratio": aspect_ratio,
            "num_images": 1,
            "output_format": "png",
            "safety_tolerance": "2",
        }
        if request.seed:
            arguments["seed"] = request.seed
        try:
            result = self._get_client(timeout).run(self.model, arguments, timeout=timeout)
        except httpx.TimeoutException as e:
            raise ProviderTimeout(self.name, "timed out") from e
        except Exception as e:  # fal_client raises its own FalClientHTTPError / httpx errors
            status = getattr(getattr(e, "response", None), "status_code", None) or getattr(
                e, "status_code", None
            )
            if status == 422 and "content" in str(e).lower():
                raise ContentRejected(self.name, str(e)[:300]) from e
            # Keep fal's message (e.g. "Exhausted balance") so the ai_calls log says why.
            raise ProviderError(self.name, f"{type(e).__name__} {status or ''}: {str(e)[:200]}") from e

        images = (result or {}).get("images") or []
        nsfw = (result or {}).get("has_nsfw_concepts") or []
        if nsfw and all(nsfw):
            raise ContentRejected(self.name, "output flagged by safety checker")
        if not images or not images[0].get("url"):
            raise ProviderError(self.name, "response contained no image")
        return ProviderImage(
            data=self._download(images[0]["url"], timeout),
            mime_type=images[0].get("content_type") or "image/png",
            model=self.model,
            cost_usd=FAL_KONTEXT_PRO_USD,
            meta={"seed": result.get("seed")},
        )

    def _download(self, url: str, timeout: float) -> bytes:
        if url.startswith("data:"):
            import base64

            return base64.b64decode(url.split(",", 1)[1])
        try:
            http = self._http or httpx.Client(timeout=timeout)
            r = http.get(url)
            r.raise_for_status()
            return r.content
        except httpx.TimeoutException as e:
            raise ProviderTimeout(self.name, "download timed out") from e
        except httpx.HTTPError as e:
            raise ProviderError(self.name, f"download failed: {e}") from e
