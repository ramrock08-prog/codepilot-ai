"""Pydantic output schemas for every AI workflow step (structured outputs only)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RCAOutput(BaseModel):
    root_cause: str = Field(min_length=5, max_length=2000)
    explanation: str = Field(min_length=1, max_length=3000)
    error_category: str = Field(default="logic_error", max_length=64)
    suspected_line: int | None = Field(default=None, ge=1, le=100000)
    evidence: list[str] = Field(min_length=1, max_length=5)
    recommended_fix: str = Field(min_length=5, max_length=2000)
    confidence: Literal["low", "medium", "high"]


class RepairOutput(BaseModel):
    root_cause: str = Field(min_length=5, max_length=2000)
    patched_code: str = Field(min_length=1, max_length=40000)
    explanation: str = Field(min_length=1, max_length=3000)
    changes: list[str] = Field(default_factory=list, max_length=20)
    risk: Literal["low", "medium", "high"]


class TestGenOutput(BaseModel):
    tests: str = Field(min_length=10, max_length=40000)
    rationale: str = Field(min_length=1, max_length=2000)
    test_summary: list[str] = Field(default_factory=list, max_length=20)


class ReviewOutput(BaseModel):
    risk: Literal["low", "medium", "high", "critical"]
    summary: str = Field(min_length=1, max_length=2000)
    concerns: list[str] = Field(default_factory=list, max_length=20)
