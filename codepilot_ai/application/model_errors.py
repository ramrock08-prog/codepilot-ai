"""Errors and value objects shared by the Model Gateway and its providers."""

from __future__ import annotations

from dataclasses import dataclass


class ProviderError(RuntimeError):
    """A provider call failed (HTTP error, bad payload, timeout...)."""

    def __init__(self, message: str, *, retryable: bool = False, kind: str = "provider_error") -> None:
        super().__init__(message)
        self.retryable = retryable
        self.kind = kind


class ProviderUnavailable(ProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=False, kind="provider_unavailable")


class ModelGatewayError(RuntimeError):
    def __init__(self, code: str, detail: str, *, attempts: list[dict[str, object]] | None = None) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.attempts = attempts or []


class BudgetExceededError(ModelGatewayError):
    def __init__(self, detail: str) -> None:
        super().__init__("budget_exceeded", detail)


@dataclass(frozen=True, slots=True)
class ProviderResult:
    text: str
    input_tokens: int
    output_tokens: int
