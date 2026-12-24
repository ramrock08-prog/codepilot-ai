from __future__ import annotations

from typing import Any

import httpx

from codepilot_ai.application.model_errors import ProviderError, ProviderResult, ProviderUnavailable


class OllamaProvider:
    """Local Ollama adapter using schema-constrained JSON output."""

    name = "ollama"

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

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
    ) -> ProviderResult:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "format": schema,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_output_tokens,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"ollama timed out after {timeout}s", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"ollama is unreachable at {self.base_url}: {exc}") from exc

        if response.status_code >= 400:
            raise ProviderError(
                f"ollama returned HTTP {response.status_code}: {response.text[:300]}",
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        try:
            data = response.json()
            text = data["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError(f"unexpected ollama response shape: {exc}") from exc

        return ProviderResult(
            text=text,
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
        )

    async def list_models(self, *, timeout: float = 2.0) -> list[str] | None:
        """Return installed model names, or None when Ollama is unreachable."""
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(f"{self.base_url}/api/tags")
            response.raise_for_status()
            return [str(item.get("name", "")) for item in response.json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            return None
