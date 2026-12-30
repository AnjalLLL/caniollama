from datetime import UTC, datetime

import pytest

from compat_registry.aggregation import (
    build_model_list,
    build_model_summary,
    build_stats,
    group_reports,
)
from compat_registry.schemas.submission import SubmissionRecord

RECORDS = [
    SubmissionRecord(
        id="1",
        model_name="qwen2.5-coder:7b",
        model_quantization="q4_K_M",
        ollama_version="0.6.2",
        suite_version="1.0.0",
        os="linux",
        case_results={"single_tool_basic": "structured_pass", "multi_tool_5x": "json_fallback"},
        timestamp=datetime(2026, 8, 1, tzinfo=UTC),
    ),
    SubmissionRecord(
        id="2",
        model_name="qwen2.5-coder:7b",
        model_quantization="q4_K_M",
        ollama_version="0.6.3",
        suite_version="1.0.0",
        os="macos",
        case_results={"single_tool_basic": "structured_pass", "multi_tool_5x": "structured_pass"},
        timestamp=datetime(2026, 8, 2, tzinfo=UTC),
    ),
    SubmissionRecord(
        id="3",
        model_name="llama3:8b",
        model_quantization=None,
        ollama_version="0.6.2",
        suite_version="1.0.0",
        os="linux",
        case_results={"single_tool_basic": "rejected"},
        timestamp=datetime(2026, 8, 1, tzinfo=UTC),
    ),
]


def test_build_model_list_counts_reports_per_model():
    entries = build_model_list(group_reports(RECORDS), "1.1.0")
    by_name = {e.model_name: e for e in entries}
    assert by_name["qwen2.5-coder:7b"].total_reports == 2
    assert by_name["llama3:8b"].total_reports == 1


@pytest.mark.parametrize(
    ("versions", "expected"),
    [
        (["1.9.0", "1.10.0"], "1.10.0"),
        (["dev", "2.0.0", "12.0.0"], "12.0.0"),
        (["alpha", "dev"], "dev"),
    ],
)
def test_build_model_list_orders_suite_versions(versions, expected):
    records = [RECORDS[0].model_copy(update={"suite_version": version}) for version in versions]
    [entry] = build_model_list(group_reports(records), "12.0.0")
    assert entry.latest_suite_version == expected


def test_build_model_summary_computes_pass_rate():
    records = [r for r in RECORDS if r.model_name == "qwen2.5-coder:7b"]
    summary = build_model_summary("qwen2.5-coder:7b", records, "1.0.0")
    rates = {r.case_id: r.pass_rate for r in summary.pass_rate_by_case}
    assert rates["single_tool_basic"] == 1.0
    assert rates["multi_tool_5x"] == 0.5


def test_build_model_summary_never_mixes_suite_versions():
    older = RECORDS[0].model_copy(update={"suite_version": "1.9.0"})
    newer = RECORDS[1].model_copy(
        update={"suite_version": "1.10.0", "case_results": {"single_tool_basic": "error"}}
    )

    latest = build_model_summary(older.model_name, [newer, older], "1.10.0")
    assert latest.suite_version == "1.10.0"
    assert latest.total_reports == 1
    assert latest.first_seen == latest.last_seen == newer.timestamp
    assert latest.per_ollama_version == {"0.6.3": 1}
    assert {r.case_id: r.pass_rate for r in latest.pass_rate_by_case} == {"single_tool_basic": 0.0}

    chosen = build_model_summary(
        older.model_name, [newer, older], "1.10.0", suite_version="1.9.0"
    )
    assert chosen.suite_version == "1.9.0"
    assert chosen.total_reports == 1
    assert {r.case_id: r.pass_rate for r in chosen.pass_rate_by_case} == {
        "multi_tool_5x": 0.0,
        "single_tool_basic": 1.0,
    }


@pytest.mark.parametrize(
    ("versions", "expected"),
    [
        (["1.0.0", "1.1.0", "999.0.0"], "1.1.0"),
        (["1.0.0", "999.0.0"], "1.0.0"),
        (["2.0.0", "999.0.0"], "999.0.0"),
    ],
)
def test_default_summary_ignores_versions_newer_than_the_current_one(versions, expected):
    records = [RECORDS[0].model_copy(update={"suite_version": version}) for version in versions]
    summary = build_model_summary(RECORDS[0].model_name, records, "1.1.0")
    assert summary.suite_version == expected


def test_build_stats_totals():
    stats = build_stats(group_reports(RECORDS), current_suite_version="1.0.0")
    assert stats.total_submissions == 3
    assert stats.total_models == 2
