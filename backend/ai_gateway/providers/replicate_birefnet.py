"""BiRefNet background removal on Replicate (`sprited/birefnet`, a community packaging of the
MIT-licensed ZhengPeng7/BiRefNet). The version hash is pinned via REPLICATE_BIREFNET_VERSION so a
re-upload by the packager cannot change behaviour under us.
"""

import io
import os
from typing import Any

import httpx

from ai_gateway.errors import NotConfigured, ProviderError, ProviderTimeout
from ai_gateway.pricing import REPLICATE_BIREFNET_USD
from ai_gateway.types import ProviderImage

MODEL = "sprited/birefnet"


class ReplicateBiRefNetRemover:
    name = "replicate_birefnet"

    def __init__(self, api_token: str, version: str, client: Any | None = None) -> None:
        if client is None and not api_token:
            raise NotConfigured(self.name, "REPLICATE_API_TOKEN is not set")
        if not version:
            raise NotConfigured(self.name, "REPLICATE_BIREFNET_VERSION is not set")
        self.model = f"{MODEL}:{version}"
        self._api_token = api_token
        self._client = client

    def estimated_cost_usd(self) -> float:
        return REPLICATE_BIREFNET_USD

    def _get_client(self, timeout: float) -> Any:
        if self._client is not None:
            return self._client
        import replicate

        # The SDK builds its own transport, which ignores HTTPS_PROXY / SSL_CERT_FILE; pass one that
        # honours them so it also works behind an egress proxy.
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
        self._client = replicate.Client(
            api_token=self._api_token,
            timeout=httpx.Timeout(timeout, connect=10.0),
            transport=httpx.HTTPTransport(proxy=proxy, trust_env=True, retries=2),
        )
        return self._client

    def remove_background(self, image: bytes, mime_type: str, *, timeout: float) -> ProviderImage:
        from replicate.exceptions import ModelError, ReplicateError

        file = io.BytesIO(image)
        file.name = "input." + mime_type.split("/")[-1]
        try:
            output = self._get_client(timeout).run(
                self.model,
                input={"image": file, "variant": "general", "output_format": "mask"},
                wait=min(int(timeout), 60),
            )
            data = _read_output(output)
        except httpx.TimeoutException as e:
            raise ProviderTimeout(self.name, "timed out") from e
        except (ModelError, ReplicateError) as e:
            raise ProviderError(self.name, f"{type(e).__name__}: {str(e)[:300]}") from e
        except httpx.HTTPError as e:
            raise ProviderError(self.name, f"{type(e).__name__}") from e
        if not data:
            raise ProviderError(self.name, "empty output")
        return ProviderImage(
            data=data, mime_type="image/png", model=self.model, cost_usd=REPLICATE_BIREFNET_USD
        )


def _read_output(output: Any) -> bytes:
    if isinstance(output, list | tuple):
        output = output[0] if output else None
    if output is None:
        return b""
    if hasattr(output, "read"):
        return output.read()
    if isinstance(output, str) and output.startswith("http"):
        r = httpx.get(output, timeout=30)
        r.raise_for_status()
        return r.content
    raise ProviderError("replicate_birefnet", f"unexpected output type {type(output).__name__}")
