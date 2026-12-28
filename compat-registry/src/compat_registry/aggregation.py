from __future__ import annotations

import re
from collections import Counter, defaultdict

from compat_registry.schemas.aggregate import (
    CasePassRate,
    ModelCompatSummary,
    ModelListEntry,
    RegistryStats,
)
from compat_registry.schemas.submission import CaseOutcome, SubmissionRecord


def _suite_version_key(version: str) -> tuple[tuple[int, ...], str]:
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
        return tuple(int(part) for part in version.split(".")), version
    # Prefer numbered suite releases and preserve lexical ordering among custom labels.
    return (), version


def build_model_list(records: list[SubmissionRecord]) -> list[ModelListEntry]:
    by_model: dict[str, list[SubmissionRecord]] = defaultdict(list)
    for record in records:
        by_model[record.model_name].append(record)

    entries = []
    for model_name, model_records in by_model.items():
        quantizations = sorted(
            {r.model_quantization for r in model_records if r.model_quantization}
        )
        latest_suite = max((r.suite_version for r in model_records), key=_suite_version_key)
        entries.append(
            ModelListEntry(
                model_name=model_name,
                quantizations=quantizations,
                total_reports=len(model_records),
                latest_suite_version=latest_suite,
            )
        )
    return sorted(entries, key=lambda e: e.total_reports, reverse=True)


def build_model_summary(
    model_name: str,
    records: list[SubmissionRecord],
    current_suite_version: str,
    suite_version: str | None = None,
) -> ModelCompatSummary:
    """Summarizes the reports of one suite version. A pass under one suite isn't
    comparable to another's.

    By default this is the newest version the model has reports for that isn't newer than
    `current_suite_version`. Submissions can claim any version, so a made-up newer one
    must not hide the real results. It's used only if there is nothing else."""

    if suite_version is None and records:
        versions = {r.suite_version for r in records}
        newest_allowed = _suite_version_key(current_suite_version)
        known = {v for v in versions if _suite_version_key(v) <= newest_allowed}
        suite_version = max(known or versions, key=_suite_version_key)
    records = [r for r in records if r.suite_version == suite_version]

    if not records:
        return ModelCompatSummary(
            model_name=model_name,
            suite_version=suite_version,
            total_reports=0,
            first_seen=None,
            last_seen=None,
            per_quantization={},
            per_ollama_version={},
            pass_rate_by_case=[],
        )

    per_quant = Counter(r.model_quantization or "unknown" for r in records)
    per_version = Counter(r.ollama_version for r in records)

    case_outcomes: dict[str, Counter[CaseOutcome]] = defaultdict(Counter)
    for record in records:
        for case_id, outcome in record.case_results.items():
            case_outcomes[case_id][outcome] += 1

    pass_rates = []
    for case_id, outcomes in sorted(case_outcomes.items()):
        total = outcomes.total()
        pass_rates.append(
            CasePassRate(
                case_id=case_id,
                pass_rate=round(outcomes[CaseOutcome.STRUCTURED_PASS] / total, 4),
                total_reports=total,
                outcomes=outcomes,
            )
        )

    timestamps = sorted(r.timestamp for r in records)

    return ModelCompatSummary(
        model_name=model_name,
        suite_version=suite_version,
        total_reports=len(records),
        first_seen=timestamps[0],
        last_seen=timestamps[-1],
        per_quantization=dict(per_quant),
        per_ollama_version=dict(per_version),
        pass_rate_by_case=pass_rates,
    )


def build_stats(records: list[SubmissionRecord], current_suite_version: str) -> RegistryStats:
    by_model = Counter(r.model_name for r in records)
    most_tested = [name for name, _ in by_model.most_common(10)]
    return RegistryStats(
        total_submissions=len(records),
        total_models=len(by_model),
        most_tested_models=most_tested,
        current_suite_version=current_suite_version,
    )
