"""Builds the gateway from settings. Providers without keys are skipped (logged), so a missing
fallback key degrades to "no fallback" instead of breaking the primary."""

import logging
from functools import lru_cache

from ai_gateway.errors import NotConfigured
from ai_gateway.gateway import AiGateway, GatewayLimits
from ai_gateway.interfaces import BackgroundRemover, SceneGenerator, SpeechGenerator, TextGenerator
from ai_gateway.providers.mock import (
    MockBackgroundRemover,
    MockSceneGenerator,
    MockSpeechGenerator,
    MockTextGenerator,
)
from app.core.config import Settings, get_settings
from app.core.db import get_session_factory
from app.core.redis import get_redis

log = logging.getLogger("ai_gateway")


def build_providers(settings: Settings) -> tuple[list[SceneGenerator], list[BackgroundRemover]]:
    if settings.ai_use_mock_providers:
        return [MockSceneGenerator("mock_scene_primary"), MockSceneGenerator("mock_scene_fallback")], [
            MockBackgroundRemover()
        ]

    from ai_gateway.providers.fal_kontext import FalKontextSceneGenerator
    from ai_gateway.providers.gemini import GeminiSceneGenerator
    from ai_gateway.providers.replicate_birefnet import ReplicateBiRefNetRemover

    generators: list[SceneGenerator] = []
    removers: list[BackgroundRemover] = []
    for build, target in (
        (
            lambda: GeminiSceneGenerator(
                settings.gemini_api_key.get_secret_value(), settings.gemini_image_model
            ),
            generators,
        ),
        (
            lambda: FalKontextSceneGenerator(
                settings.fal_key.get_secret_value(), settings.fal_kontext_endpoint
            ),
            generators,
        ),
        (
            lambda: ReplicateBiRefNetRemover(
                settings.replicate_api_token.get_secret_value(), settings.replicate_birefnet_version
            ),
            removers,
        ),
    ):
        try:
            target.append(build())
        except NotConfigured as e:
            log.warning("AI provider disabled: %s", e)
    return generators, removers


def build_media_providers(settings: Settings) -> tuple[list[TextGenerator], list[SpeechGenerator]]:
    """Video director (text) and voice-over (speech) providers."""
    if settings.ai_use_mock_providers:
        return [MockTextGenerator()], [MockSpeechGenerator()]
    from ai_gateway.providers.gemini_text import GeminiSpeechGenerator, GeminiTextGenerator

    key = settings.gemini_api_key.get_secret_value()
    texts: list[TextGenerator] = []
    speech: list[SpeechGenerator] = []
    try:
        texts.append(GeminiTextGenerator(key, settings.gemini_text_model))
        speech.append(GeminiSpeechGenerator(key, settings.gemini_tts_model))
    except NotConfigured as e:
        log.warning("AI provider disabled: %s", e)
    return texts, speech


def build_gateway(settings: Settings | None = None) -> AiGateway:
    settings = settings or get_settings()
    generators, removers = build_providers(settings)
    texts, speech = build_media_providers(settings)
    return AiGateway(
        session_factory=get_session_factory(),
        redis_client=get_redis(),
        scene_generators=generators,
        background_removers=removers,
        text_generators=texts,
        speech_generators=speech,
        limits=GatewayLimits(
            timeout_seconds=settings.ai_provider_timeout_seconds,
            scene_per_hour=settings.ai_scene_rate_limit_per_hour,
            cutout_per_hour=settings.ai_cutout_rate_limit_per_hour,
            credits_per_scene=settings.credits_per_ai_scene,
        ),
    )


@lru_cache
def get_gateway() -> AiGateway:
    return build_gateway()
