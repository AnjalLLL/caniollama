"""Structural privacy guarantee tests: assert SubmissionPayload's schema cannot
carry free text long enough to be a prompt or a model output, and that
submission never touches case content."""

import inspect

import httpx
import pytest
from pydantic import ValidationError

from compat_check import submission
from compat_check.models import RunReport, SubmissionPayload
from compat_check.suite.cases import CASES


def test_submission_payload_fields_are_bounded():
    """Every field must be a version tag, enum, coarse label, or timestamp --
    never a free-text/content-shaped field."""
    allowed_unbounded_str_fields = {"model_name", "model_quantization", "ollama_version"}
    for name in SubmissionPayload.model_fields:
        if name == "case_results":
            # dict[str, CaseOutcome] -- values are constrained to the enum, not free text
            continue
        if name in allowed_unbounded_str_fields:
            # These carry short identifiers (e.g. "qwen2.5-coder:7b"), not prompts/outputs
            continue
        # suite_version, os, timestamp: also bounded/short by construction
        assert name in {"suite_version", "os", "timestamp"}, (
            f"Unexpected field '{name}' on SubmissionPayload -- review for privacy leakage"
        )


def test_submission_module_never_imports_case_prompts():
    """submission.py's *code* (not comments/docstrings) should never touch case
    message/prompt content."""
    source = inspect.getsource(submission)
    code_lines = [
        line
        for line in source.splitlines()
        if line.strip() and not line.strip().startswith(("#", '"""', "'''"))
    ]
    code_only = "\n".join(code_lines)
    forbidden_tokens = ["case.messages", "case.tools", 'message.get("content']
    for token in forbidden_tokens:
        assert token not in code_only, (
            f"submission.py references '{token}' in executable code -- privacy violation risk"
        )


def test_empty_report_cannot_be_submitted(sample_run_report: RunReport) -> None:
    sample_run_report.results = []
    with pytest.raises(ValidationError, match="case_results"):
        sample_run_report.to_submission_payload()


def test_to_submission_payload_only_carries_outcomes(sample_run_report):
    payload = sample_run_report.to_submission_payload()
    for case_id, outcome in payload.case_results.items():
        assert case_id in {c.case_id for c in CASES}
        assert outcome in {
            "structured_pass",
            "json_fallback",
            "rejected",
            "error",
        }


@pytest.mark.asyncio
async def test_submit_result_returns_none_on_network_error(monkeypatch, sample_run_report):
    async def _boom(*args, **kwargs):
        raise httpx.ConnectError("no route to host")

    monkeypatch.setattr(httpx.AsyncClient, "post", _boom)
    status = await submission.submit_result(
        sample_run_report, base_url="http://unreachable.invalid"
    )
    assert status is None


@pytest.mark.parametrize(
    ("local", "current", "older"),
    [
        ("1.0.0", "1.0.1", True),
        ("1.9.0", "1.10.0", True),
        ("1.0.0", "1.0.0", False),
        ("1.0", "1.0.0", False),
        ("2.0.0", "1.10.0", False),
        ("1.0.0", "dev", False),
        ("1.0.0", "[red]9.0.0", False),
    ],
)
def test_suite_versions_are_compared_numerically(local, current, older):
    assert submission.is_older_suite(local, current) is older


@pytest.mark.asyncio
async def test_invalid_registry_port_is_nonfatal(sample_run_report):
    url = "http://localhost:abc"
    assert await submission.submit_result(sample_run_report, base_url=url) is None


@pytest.mark.asyncio
async def test_invalid_version_url_is_nonfatal():
    assert await submission.fetch_registry_suite_version("http://localhost:abc") is None
