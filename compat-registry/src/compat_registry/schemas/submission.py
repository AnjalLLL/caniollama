"""Mirrors compat-check's `SubmissionPayload` shape. Kept as an independently
maintained schema (not a shared package) so the two repos stay decoupled --
see docs/registry/data-format.md at the repo root, which is the actual source of truth both sides follow."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator


class CaseOutcome(str, Enum):
    STRUCTURED_PASS = "structured_pass"
    JSON_IN_CONTENT_FALLBACK = "json_fallback"
    WRONG_TOOL = "wrong_tool"
    NO_TOOL_CALL = "no_tool_call"
    REJECTED_BY_BACKEND = "rejected"
    TIMEOUT_OR_ERROR = "error"


class _SubmissionMetadata(BaseModel):
    model_name: str = Field(min_length=1, max_length=200)
    model_quantization: str | None = Field(default=None, max_length=50)
    ollama_version: str = Field(min_length=1, max_length=50)
    suite_version: str = Field(min_length=1, max_length=50)
    timestamp: datetime

    @field_validator("timestamp")
    @classmethod
    def _assume_utc(cls, value: datetime) -> datetime:
        # Naive and aware datetimes can't be compared, which would break aggregation.
        return value if value.tzinfo else value.replace(tzinfo=UTC)


class SubmissionIn(_SubmissionMetadata):
    os: Literal["linux", "macos", "windows", "other"]
    case_results: dict[Annotated[str, Field(max_length=100)], CaseOutcome] = Field(max_length=50)


class SubmissionRecord(_SubmissionMetadata):
    id: str
    # Stored records can contain older OS values and case results beyond current limits.
    os: str = Field(min_length=1, max_length=20)
    case_results: dict[str, CaseOutcome]
