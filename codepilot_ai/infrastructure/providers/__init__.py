"""Model provider adapters used behind the Model Gateway (ADR-004)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from codepilot_ai.application.model_errors import ProviderResult


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    async def complete(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        temperature: float,
        max_output_tokens: int,
        timeout: float,
    ) -> ProviderResult: ...
