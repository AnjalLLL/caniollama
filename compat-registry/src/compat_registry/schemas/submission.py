"""Mirrors compat-check's `SubmissionPayload` shape. Kept as an independently
maintained schema (not a shared package) so the two repos stay decoupled --
see docs/registry/data-format.md at the repo root, which is the actual source of truth both sides follow."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, Field, field_validator


class OsName(str, Enum):
    LINUX = "linux"
    MACOS = "macos"
    WINDOWS = "windows"
    OTHER = "other"


class CaseOutcome(str, Enum):
    STRUCTURED_PASS = "structured_pass"
    JSON_IN_CONTENT_FALLBACK = "json_fallback"
    WRONG_TOOL = "wrong_tool"
    NO_TOOL_CALL = "no_tool_call"
    REJECTED_BY_BACKEND = "rejected"
    TIMEOUT_OR_ERROR = "error"


class SubmissionIn(BaseModel):
    model_name: str = Field(min_length=1, max_length=200)
    model_quantization: str | None = Field(default=None, max_length=50)
    ollama_version: str = Field(min_length=1, max_length=50)
    suite_version: str = Field(min_length=1, max_length=50)
    os: OsName
    case_results: dict[Annotated[str, Field(max_length=100)], CaseOutcome] = Field(max_length=50)
    timestamp: datetime

    @field_validator("timestamp")
    @classmethod
    def _assume_utc(cls, value: datetime) -> datetime:
        # Naive and aware datetimes can't be compared, which would break aggregation.
        return value if value.tzinfo else value.replace(tzinfo=UTC)


class SubmissionRecord(SubmissionIn):
    id: str
    # No size limits here: records stored before the limits existed must stay readable.
    case_results: dict[str, CaseOutcome]
    # Records stored before `os` was validated can hold any short string.
    os: str  # type: ignore[assignment]
