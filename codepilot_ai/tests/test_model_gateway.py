from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from codepilot_ai.application.model_errors import (
    BudgetExceededError,
    ModelGatewayError,
    ProviderError,
    ProviderResult,
)
from codepilot_ai.application.model_gateway import ModelGateway, redact_secrets
from codepilot_ai.config import Settings
from codepilot_ai.infrastructure.database import Base
from codepilot_ai.infrastructure.models import ModelCall, Organization


class Answer(BaseModel):
    value: int
    label: str


class FakeProvider:
    def __init__(self, name: str, results: list[Any]) -> None:
        self.name = name
        self.results = list(results)
        self.calls: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> ProviderResult:
        self.calls.append(kwargs)
        if not self.results:
            raise ProviderError("no scripted response", retryable=False)
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, ProviderResult):
            return item
        return ProviderResult(text=str(item), input_tokens=10, output_tokens=5)


def make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "ai_provider": "ollama",
        "ai_fallback_provider": "",
        "ai_max_repair_attempts": 1,
        "ai_max_calls_per_request": 8,
        "ai_max_tokens_per_request": 60000,
        "ai_timeout_seconds": 30.0,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[call-arg]


def run_with_session(scenario):
    async def runner():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                org_id = uuid.uuid4()
                session.add(Organization(id=org_id, name="Test", slug=f"test-{org_id.hex[:6]}"))
                await session.commit()
                return await scenario(session, org_id)
        finally:
            await engine.dispose()

    return asyncio.run(runner())


def test_valid_structured_response_is_cached_and_telemetried() -> None:
    async def scenario(session: AsyncSession, org_id: uuid.UUID) -> None:
        provider = FakeProvider("ollama", ['{"value": 7, "label": "gcd"}'])
        gateway = ModelGateway({"ollama": provider}, make_settings(), session=session)
        result = await gateway.generate(
            task="rca",
            prompt="code with bug",
            schema=Answer,
            system="sys",
            org_id=org_id,
        )
        assert result.data == Answer(value=7, label="gcd")
        assert result.cached is False
        assert len(provider.calls) == 1

        cached = await gateway.generate(
            task="rca",
            prompt="code with bug",
            schema=Answer,
            system="sys",
            org_id=org_id,
        )
        assert cached.cached is True
        assert len(provider.calls) == 1

        calls = (await session.execute(select(ModelCall).where(ModelCall.org_id == org_id))).scalars().all()
        assert [c.outcome for c in calls] == ["ok", "ok"]
        assert calls[1].cached is True
        assert calls[0].input_tokens == 10

    run_with_session(scenario)


def test_invalid_output_triggers_validation_repair_attempt() -> None:
    async def scenario(session: AsyncSession, org_id: uuid.UUID) -> None:
        provider = FakeProvider(
            "ollama",
            ["not json", '{"value": "wrong", "label": "x"}', '{"value": 3, "label": "ok"}'],
        )
        gateway = ModelGateway({"ollama": provider}, make_settings(ai_max_repair_attempts=2), session=session)
        result = await gateway.generate(
            task="rca", prompt="p", schema=Answer, system="s", org_id=org_id, use_cache=False
        )
        assert result.attempts == 3
        assert len(provider.calls) == 3
        assert "rejected by the validator" in provider.calls[1]["prompt"]
        outcomes = (await session.execute(select(ModelCall.outcome))).scalars().all()
        assert outcomes == ["invalid", "invalid", "ok"]

    run_with_session(scenario)


def test_fallback_provider_used_after_validation_failures() -> None:
    async def scenario(session: AsyncSession, org_id: uuid.UUID) -> None:
        primary = FakeProvider("ollama", ["bad json", "still bad"])
        fallback = FakeProvider("groq", ['{"value": 5, "label": "fallback"}'])
        settings = make_settings(ai_provider="ollama", ai_fallback_provider="groq", ai_max_repair_attempts=1)
        gateway = ModelGateway({"ollama": primary, "groq": fallback}, settings, session=session)
        result = await gateway.generate(
            task="rca",
            prompt="p",
            schema=Answer,
            system="s",
            org_id=org_id,
            policy="external_allowed",
            allowed_providers=["groq"],
        )
        assert result.provider == "groq"
        assert result.data.value == 5
        assert len(primary.calls) == 2
        assert len(fallback.calls) == 1

    run_with_session(scenario)


def test_local_only_policy_blocks_external_provider() -> None:
    async def scenario(session: AsyncSession, org_id: uuid.UUID) -> None:
        groq = FakeProvider("groq", ['{"value": 1, "label": "x"}'])
        settings = make_settings(ai_provider="groq")
        gateway = ModelGateway({"groq": groq}, settings, session=session)
        with pytest.raises(ModelGatewayError) as excinfo:
            await gateway.generate(task="rca", prompt="p", schema=Answer, system="s", org_id=org_id)
        assert excinfo.value.code == "all_providers_failed"
        assert groq.calls == []
        calls = (await session.execute(select(ModelCall).where(ModelCall.org_id == org_id))).scalars().all()
        assert calls[0].outcome == "blocked"

    run_with_session(scenario)


def test_budget_cap_stops_repeated_repairs() -> None:
    async def scenario(session: AsyncSession, org_id: uuid.UUID) -> None:
        provider = FakeProvider("ollama", ["bad", "bad", "bad"])
        settings = make_settings(ai_max_repair_attempts=5, ai_max_calls_per_request=2)
        gateway = ModelGateway({"ollama": provider}, settings, session=session)
        with pytest.raises(BudgetExceededError):
            await gateway.generate(task="rca", prompt="p", schema=Answer, system="s", org_id=org_id)

    run_with_session(scenario)


def test_redact_secrets_removes_credentials() -> None:
    text = "api_key=supersecret123 token: abcdef123456 use gsk_ABCDEFGHIJKLMNOPQRSTUV"
    redacted = redact_secrets(text)
    assert "supersecret123" not in redacted
    assert "abcdef123456" not in redacted
    assert "gsk_ABCDEFGHIJKLMNOPQRSTUV" not in redacted
    assert redacted.count("[REDACTED]") == 3
