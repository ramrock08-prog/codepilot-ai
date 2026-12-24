"""Model Gateway: policy, routing, validation, caching and telemetry (ADR-004).

Workflows depend only on :class:`ModelGateway`; provider-specific HTTP code
lives in ``codepilot_ai.infrastructure.providers``. Every call is validated
against a Pydantic schema, with bounded repair retries and fallback.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.application.model_errors import (
    BudgetExceededError,
    ModelGatewayError,
    ProviderError,
)
from codepilot_ai.config import Settings
from codepilot_ai.infrastructure.models import ModelCache, ModelCall
from codepilot_ai.infrastructure.providers import LLMProvider

T = TypeVar("T", bound=BaseModel)

LOCAL_PROVIDERS = frozenset({"ollama"})

# USD per million tokens (input, output). Local models are free.
PRICING: dict[str, tuple[float, float]] = {
    "groq": (0.59, 0.79),
    # Approximate public list pricing; free-tier quotas may make actual cost zero.
    "gemini": (0.10, 0.40),
}

PROFILE_DEFAULTS: dict[str, dict[str, float | int]] = {
    "rca": {"max_output_tokens": 1200, "temperature": 0.0},
    "repair": {"max_output_tokens": 2048, "temperature": 0.0},
    "test_gen": {"max_output_tokens": 2400, "temperature": 0.0},
    "review": {"max_output_tokens": 900, "temperature": 0.0},
    "explain": {"max_output_tokens": 700, "temperature": 0.1},
}

_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(gsk_[A-Za-z0-9_\-]{16,}|sk-[A-Za-z0-9_\-]{16,}|AIza[0-9A-Za-z_\-]{20,}|ghp_[A-Za-z0-9]{20,})"),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password)\b(\s*[:=]\s*)(['\"]?)([^\s'\",;]{6,})\3"),
]


def redact_secrets(text: str) -> str:
    """Remove common credential shapes and secret assignments from prompts."""
    redacted = _SECRET_PATTERNS[0].sub("[REDACTED]", text)
    redacted = _SECRET_PATTERNS[1].sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", redacted)
    return redacted


@dataclass(frozen=True, slots=True)
class ProfileStep:
    provider: str
    model: str
    max_output_tokens: int
    temperature: float


@dataclass(slots=True)
class GatewayResult[T: BaseModel]:
    data: T
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cached: bool
    attempts: int


@dataclass(slots=True)
class _CircuitBreaker:
    threshold: int = 3
    cooldown_seconds: float = 30.0
    _failures: dict[str, int] = field(default_factory=dict, init=False, repr=False)
    _open_until: dict[str, float] = field(default_factory=dict, init=False, repr=False)

    def is_open(self, provider: str) -> bool:
        until = self._open_until.get(provider, 0.0)
        if until and time.monotonic() >= until:
            self._open_until.pop(provider, None)
            self._failures[provider] = 0
            return False
        return until > 0.0

    def record_failure(self, provider: str) -> None:
        count = self._failures.get(provider, 0) + 1
        self._failures[provider] = count
        if count >= self.threshold:
            self._open_until[provider] = time.monotonic() + self.cooldown_seconds

    def record_success(self, provider: str) -> None:
        self._failures[provider] = 0
        self._open_until.pop(provider, None)


class ModelGateway:
    """Single entry point for every model call in the application layer."""

    def __init__(
        self,
        providers: Mapping[str, LLMProvider],
        settings: Settings,
        *,
        session: AsyncSession | None = None,
        breaker: _CircuitBreaker | None = None,
    ) -> None:
        self.providers = dict(providers)
        self.settings = settings
        self.session = session
        self.breaker = breaker or _CircuitBreaker()

    # ------------------------------------------------------------------ profiles
    def profile_for(self, task: str) -> list[ProfileStep]:
        if task not in PROFILE_DEFAULTS:
            raise ModelGatewayError("unknown_task", f"no profile configured for task '{task}'")
        defaults = PROFILE_DEFAULTS[task]
        chain = [self.settings.ai_provider]
        fallback = (self.settings.ai_fallback_provider or "").strip()
        if fallback and fallback not in chain:
            chain.append(fallback)
        steps: list[ProfileStep] = []
        for provider in chain:
            if provider == "ollama":
                model = self.settings.ollama_model
            elif provider == "groq":
                model = self.settings.groq_model
            elif provider == "gemini":
                model = self.settings.gemini_model
            else:
                raise ModelGatewayError("unknown_provider", f"unknown provider '{provider}'")
            steps.append(
                ProfileStep(
                    provider=provider,
                    model=model,
                    max_output_tokens=int(defaults["max_output_tokens"]),
                    temperature=float(defaults["temperature"]),
                )
            )
        return steps

    @staticmethod
    def provider_allowed(
        provider: str, policy: str, allowed_providers: Iterable[str]
    ) -> bool:
        if provider in LOCAL_PROVIDERS:
            return True
        if policy != "external_allowed":
            return False
        allow = {item.strip() for item in allowed_providers if item and item.strip()}
        return provider in allow

    # ------------------------------------------------------------------ public API
    async def generate(
        self,
        *,
        task: str,
        prompt: str,
        schema: type[T],
        system: str,
        org_id: uuid.UUID,
        run_id: uuid.UUID | None = None,
        policy: str = "local_only",
        allowed_providers: Iterable[str] = (),
        prompt_version: str = "v1",
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        extra_validator: Callable[[T], None] | None = None,
        use_cache: bool = True,
    ) -> GatewayResult[T]:
        started = time.monotonic()
        redacted_prompt = redact_secrets(prompt)[: self.settings.ai_max_prompt_chars]
        schema_obj = schema.model_json_schema()
        schema_version = _hash(json.dumps(schema_obj, sort_keys=True))[:12]
        budget_calls = 0
        tokens_used = 0
        attempts_log: list[dict[str, object]] = []
        max_wall = self.settings.ai_timeout_seconds * 2 + 5
        allow_list = list(allowed_providers)

        for step in self.profile_for(task):
            step_temp = step.temperature if temperature is None else temperature
            step_max = step.max_output_tokens if max_output_tokens is None else max_output_tokens
            params = {
                "task": task,
                "prompt_version": prompt_version,
                "schema_version": schema_version,
                "temperature": step_temp,
                "max_output_tokens": step_max,
            }

            if not self.provider_allowed(step.provider, policy, allow_list):
                await self._record(
                    org_id=org_id,
                    run_id=run_id,
                    task=task,
                    provider=step.provider,
                    model=step.model,
                    prompt_version=prompt_version,
                    outcome="blocked",
                    error="provider blocked by tenant AI policy",
                )
                attempts_log.append({"provider": step.provider, "outcome": "blocked"})
                continue

            if self.breaker.is_open(step.provider):
                attempts_log.append({"provider": step.provider, "outcome": "circuit_open"})
                continue

            provider = self.providers.get(step.provider)
            if provider is None:
                attempts_log.append({"provider": step.provider, "outcome": "not_configured"})
                continue

            cache_key = _cache_key(org_id, step.provider, step.model, params, redacted_prompt)
            if use_cache:
                cached = await self._cache_get(org_id, cache_key, schema)
                if cached is not None and (extra_validator is None or _runs_validator(extra_validator, cached)):
                    await self._record(
                        org_id=org_id,
                        run_id=run_id,
                        task=task,
                        provider=step.provider,
                        model=step.model,
                        prompt_version=prompt_version,
                        outcome="ok",
                        cached=True,
                    )
                    return GatewayResult(
                        data=cached,
                        provider=step.provider,
                        model=step.model,
                        input_tokens=0,
                        output_tokens=0,
                        latency_ms=int((time.monotonic() - started) * 1000),
                        cached=True,
                        attempts=0,
                    )

            current_prompt = redacted_prompt
            validation_attempts = 1 + max(0, self.settings.ai_max_repair_attempts)
            transient_retries = 2
            for attempt_index in range(validation_attempts):
                result = None
                last_error = ""
                for transient in range(transient_retries):
                    self._check_budget(
                        budget_calls, tokens_used, started, max_wall, system, current_prompt
                    )
                    call_started = time.monotonic()
                    try:
                        result = await provider.complete(
                            model=step.model,
                            system=system,
                            prompt=current_prompt,
                            schema=schema_obj,
                            temperature=step_temp,
                            max_output_tokens=step_max,
                            timeout=self.settings.ai_timeout_seconds,
                        )
                    except ProviderError as exc:
                        latency_ms = int((time.monotonic() - call_started) * 1000)
                        budget_calls += 1
                        last_error = str(exc)
                        await self._record(
                            org_id=org_id,
                            run_id=run_id,
                            task=task,
                            provider=step.provider,
                            model=step.model,
                            prompt_version=prompt_version,
                            latency_ms=latency_ms,
                            outcome="error",
                            error=last_error[:1000],
                        )
                        if exc.retryable and transient + 1 < transient_retries:
                            await asyncio.sleep(min(0.4 * (2**transient), 2.0))
                            continue
                        break
                    latency_ms = int((time.monotonic() - call_started) * 1000)
                    budget_calls += 1
                    tokens_used += result.input_tokens + result.output_tokens
                    estimated_cost = _estimate_cost(
                        step.provider, result.input_tokens, result.output_tokens
                    )
                    parsed, error = _validate(result.text, schema, extra_validator)
                    if parsed is not None:
                        await self._record(
                            org_id=org_id,
                            run_id=run_id,
                            task=task,
                            provider=step.provider,
                            model=step.model,
                            prompt_version=prompt_version,
                            input_tokens=result.input_tokens,
                            output_tokens=result.output_tokens,
                            latency_ms=latency_ms,
                            estimated_cost=estimated_cost,
                            outcome="ok",
                        )
                        self.breaker.record_success(step.provider)
                        if use_cache:
                            await self._cache_put(
                                org_id, cache_key, task, step.provider, step.model, parsed
                            )
                        return GatewayResult(
                            data=parsed,
                            provider=step.provider,
                            model=step.model,
                            input_tokens=result.input_tokens,
                            output_tokens=result.output_tokens,
                            latency_ms=int((time.monotonic() - started) * 1000),
                            cached=False,
                            attempts=attempt_index + 1,
                        )
                    # Schema-invalid output: record it, repair once or twice if allowed.
                    await self._record(
                        org_id=org_id,
                        run_id=run_id,
                        task=task,
                        provider=step.provider,
                        model=step.model,
                        prompt_version=prompt_version,
                        input_tokens=result.input_tokens,
                        output_tokens=result.output_tokens,
                        latency_ms=latency_ms,
                        estimated_cost=estimated_cost,
                        outcome="invalid",
                        error=error[:1000],
                    )
                    last_error = error
                    attempts_log.append(
                        {"provider": step.provider, "outcome": "invalid", "error": error[:200]}
                    )
                    current_prompt = (
                        redacted_prompt
                        + "\n\n---\nYour previous JSON response was rejected by the validator: "
                        + error[:800]
                        + "\nReturn a corrected JSON object that matches the schema exactly."
                    )
                    break  # move to next validation attempt

                if result is None:
                    self.breaker.record_failure(step.provider)
                    attempts_log.append({"provider": step.provider, "outcome": "error", "error": last_error[:200]})
                    break  # fallback to the next provider

            else:
                self.breaker.record_failure(step.provider)

        raise ModelGatewayError(
            "all_providers_failed",
            "no provider produced a valid response (last errors: "
            + "; ".join(str(a.get("error") or a.get("outcome")) for a in attempts_log[-3:])
            + ")",
            attempts=attempts_log,
        )

    # ------------------------------------------------------------------ internals
    def _check_budget(
        self,
        calls: int,
        tokens_used: int,
        started: float,
        max_wall: float,
        system: str,
        prompt: str,
    ) -> None:
        if calls + 1 > self.settings.ai_max_calls_per_request:
            raise BudgetExceededError(
                f"call budget exceeded ({self.settings.ai_max_calls_per_request} calls)"
            )
        if time.monotonic() - started > max_wall:
            raise BudgetExceededError(f"wall-time budget exceeded ({max_wall:.0f}s)")
        estimated_input = (len(system) + len(prompt)) // 4
        if tokens_used + estimated_input > self.settings.ai_max_tokens_per_request:
            raise BudgetExceededError(
                f"token budget exceeded ({self.settings.ai_max_tokens_per_request} tokens)"
            )

    async def _record(
        self,
        *,
        org_id: uuid.UUID,
        run_id: uuid.UUID | None,
        task: str,
        provider: str,
        model: str,
        prompt_version: str,
        outcome: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int = 0,
        estimated_cost: float = 0.0,
        error: str | None = None,
        cached: bool = False,
    ) -> None:
        if self.session is None:
            return
        self.session.add(
            ModelCall(
                org_id=org_id,
                run_id=run_id,
                task=task,
                provider=provider,
                model=model,
                prompt_version=prompt_version,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                estimated_cost=estimated_cost,
                outcome=outcome,
                error=error,
                cached=cached,
            )
        )
        await self.session.flush()

    async def _cache_get(
        self, org_id: uuid.UUID, cache_key: str, schema: type[T]
    ) -> T | None:
        if self.session is None:
            return None
        result = await self.session.execute(
            select(ModelCache).where(
                ModelCache.org_id == org_id, ModelCache.cache_key == cache_key
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        parsed, _ = _validate(row.response, schema, None)
        return parsed

    async def _cache_put(
        self,
        org_id: uuid.UUID,
        cache_key: str,
        task: str,
        provider: str,
        model: str,
        parsed: BaseModel,
    ) -> None:
        if self.session is None:
            return
        existing = await self.session.execute(
            select(ModelCache.id).where(
                ModelCache.org_id == org_id, ModelCache.cache_key == cache_key
            )
        )
        if existing.scalar_one_or_none() is not None:
            return
        self.session.add(
            ModelCache(
                org_id=org_id,
                cache_key=cache_key,
                task=task,
                provider=provider,
                model=model,
                response=parsed.model_dump_json(),
            )
        )
        await self.session.flush()


def _validate[T: BaseModel](
    text: str, schema: type[T], extra_validator: Callable[[T], None] | None
) -> tuple[T | None, str]:
    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        return None, f"invalid JSON: {exc}"
    try:
        parsed = schema.model_validate(raw)
    except ValidationError as exc:
        return None, f"schema validation failed: {exc.errors(include_url=False)}"
    if extra_validator is not None:
        try:
            extra_validator(parsed)
        except ValueError as exc:
            return None, f"validation failed: {exc}"
    return parsed, ""


def _runs_validator[T: BaseModel](validator: Callable[[T], None], value: T) -> bool:
    try:
        validator(value)
    except ValueError:
        return False
    return True


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _cache_key(
    org_id: uuid.UUID,
    provider: str,
    model: str,
    params: dict[str, Any],
    prompt: str,
) -> str:
    payload = json.dumps(
        {
            "org": str(org_id),
            "provider": provider,
            "model": model,
            "params": params,
            "prompt": prompt,
        },
        sort_keys=True,
    )
    return _hash(payload)


def _estimate_cost(provider: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = PRICING.get(provider, (0.0, 0.0))
    return round((input_tokens * price_in + output_tokens * price_out) / 1_000_000, 6)
