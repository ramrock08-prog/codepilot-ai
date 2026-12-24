from __future__ import annotations

from typing import Any

import httpx

from codepilot_ai.application.model_errors import ProviderError, ProviderResult, ProviderUnavailable


class OpenAICompatibleProvider:
    """OpenAI-compatible chat-completions adapter (Groq, Gemini compat API, ...)."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.groq.com/openai/v1",
        *,
        name: str = "groq",
    ) -> None:
        self.name = name
        self.api_key = api_key.strip()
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
        if not self.api_key:
            raise ProviderUnavailable(
                f"{self.name} is not configured (set CODEPILOT_{self.name.upper()}_API_KEY)"
            )

        schema_format: dict[str, Any] = {
            "type": "json_schema",
            "json_schema": {
                "name": "structured_output",
                "schema": schema,
                "strict": True,
            },
        }
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_output_tokens,
            "response_format": schema_format,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions", json=payload, headers=headers
                )
                if response.status_code == 400 and "response_format" in response.text.lower():
                    # Some OpenAI-compatible servers only support JSON-object mode.
                    payload["response_format"] = {"type": "json_object"}
                    response = await client.post(
                        f"{self.base_url}/chat/completions", json=payload, headers=headers
                    )
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.name} timed out after {timeout}s", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"{self.name} is unreachable: {exc}") from exc

        if response.status_code in (401, 403):
            raise ProviderError(
                f"{self.name} authentication failed (invalid or expired API key)",
                retryable=False,
                kind="auth_failed",
            )
        if response.status_code >= 400:
            raise ProviderError(
                f"{self.name} returned HTTP {response.status_code}: {response.text[:300]}",
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"unexpected {self.name} response shape: {exc}") from exc

        return ProviderResult(
            text=text,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )


GroqProvider = OpenAICompatibleProvider
