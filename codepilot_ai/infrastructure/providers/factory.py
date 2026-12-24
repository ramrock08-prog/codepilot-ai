from __future__ import annotations

from typing import TYPE_CHECKING

from codepilot_ai.config import Settings
from codepilot_ai.config import settings as default_settings
from codepilot_ai.infrastructure.providers.groq import OpenAICompatibleProvider
from codepilot_ai.infrastructure.providers.ollama import OllamaProvider

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from codepilot_ai.application.model_gateway import ModelGateway
    from codepilot_ai.infrastructure.providers import LLMProvider


def build_providers(config: Settings | None = None) -> dict[str, LLMProvider]:
    cfg = config or default_settings
    return {
        "ollama": OllamaProvider(cfg.ollama_url),
        "groq": OpenAICompatibleProvider(cfg.groq_api_key, cfg.groq_base_url, name="groq"),
        "gemini": OpenAICompatibleProvider(cfg.gemini_api_key, cfg.gemini_base_url, name="gemini"),
    }


def build_gateway(
    session: AsyncSession | None = None, config: Settings | None = None
) -> ModelGateway:
    from codepilot_ai.application.model_gateway import ModelGateway, _CircuitBreaker

    cfg = config or default_settings
    # One breaker per process so repeated outages stay open across requests.
    global _SHARED_BREAKER
    try:
        breaker = _SHARED_BREAKER
    except NameError:
        breaker = _SHARED_BREAKER = _CircuitBreaker()
    return ModelGateway(build_providers(cfg), cfg, session=session, breaker=breaker)
