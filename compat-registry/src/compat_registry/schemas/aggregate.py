from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

from pydantic import BaseModel

from compat_registry.schemas.submission import CaseOutcome


class ReportGroup(NamedTuple):
    """How many reports share a model, quantization and suite version."""

    model_name: str
    model_quantization: str | None
    suite_version: str
    reports: int


class ModelListEntry(BaseModel):
    model_name: str
    quantizations: list[str]
    total_reports: int
    latest_suite_version: str


class CasePassRate(BaseModel):
    case_id: str
    pass_rate: float
    total_reports: int
    outcomes: dict[CaseOutcome, int]


class ModelCompatSummary(BaseModel):
    model_name: str
    suite_version: str | None
    total_reports: int
    first_seen: datetime | None
    last_seen: datetime | None
    per_quantization: dict[str, int]
    per_ollama_version: dict[str, int]
    pass_rate_by_case: list[CasePassRate]


class RegistryStats(BaseModel):
    total_submissions: int
    total_models: int
    most_tested_models: list[str]
    current_suite_version: str
