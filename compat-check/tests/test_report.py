from io import StringIO

import pytest
from rich.console import Console

from compat_check.models import CaseOutcome, CaseResult, RunReport
from compat_check.report import render_report


@pytest.mark.parametrize(
    ("quantization", "quantization_label"),
    [("Q4_K_M", "Q4_K_M"), (None, "unknown")],
)
def test_render_report_includes_all_outcomes(
    quantization: str | None, quantization_label: str
) -> None:
    labels = {
        CaseOutcome.STRUCTURED_PASS: "structured pass",
        CaseOutcome.JSON_IN_CONTENT_FALLBACK: "json fallback",
        CaseOutcome.WRONG_TOOL: "wrong tool",
        CaseOutcome.NO_TOOL_CALL: "no tool call",
        CaseOutcome.REJECTED_BY_BACKEND: "rejected by backend",
        CaseOutcome.TIMEOUT_OR_ERROR: "error / timeout",
    }
    results = [
        CaseResult(case_id=f"case-{outcome.value}", outcome=outcome) for outcome in CaseOutcome
    ]
    results[0].latency_ms = 25
    results[0].detail = "synthetic result"
    report = RunReport(
        model_name="test-model",
        model_quantization=quantization,
        ollama_version="0.1.0",
        suite_version="1",
        os_name="test-os",
        results=results,
    )
    console = Console(file=StringIO(), record=True, width=120, color_system=None)

    render_report(report, console)

    output = console.export_text()
    assert f"test-model (quant: {quantization_label}," in output
    for result in results:
        row = next(line for line in output.splitlines() if result.case_id in line)
        assert labels[result.outcome] in row
        if result.latency_ms is not None:
            assert "25 ms" in row
            assert "synthetic result" in row
    assert "1/6 cases returned structured tool calls." in output


def test_render_report_escapes_ollama_error_markup() -> None:
    result = CaseResult(
        case_id="case-error",
        outcome=CaseOutcome.TIMEOUT_OR_ERROR,
        detail="HTTP 400: [bold]model does not support chat[/]",
    )
    report = RunReport(
        model_name="test-model",
        model_quantization=None,
        ollama_version="0.1.0",
        suite_version="1",
        os_name="test-os",
        results=[result],
    )
    console = Console(file=StringIO(), record=True, width=120, color_system=None)

    render_report(report, console)

    row = next(line for line in console.export_text().splitlines() if "case-error" in line)
    assert "[bold]model does not support chat[/]" in row
