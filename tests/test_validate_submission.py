"""Exercise the same validator command used by the submission workflow."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_submission.py"


@pytest.mark.parametrize(
    ("folder", "updates", "expected"),
    [
        ("zed_1b", {}, None),
        ("zed_1b", {"timestamp": "not a date"}, "date-time"),
        ("elsewhere", {}, "Expected the report directly under results/zed_1b/"),
        ("zed_1b", {"case_results": {}}, "non-empty"),
    ],
)
def test_validate_report(tmp_path, folder, updates, expected):
    results = tmp_path / "results"
    path = results / folder / "report.json"
    path.parent.mkdir(parents=True)
    data = {
        "model_name": "zed:1b",
        "ollama_version": "0.1",
        "suite_version": "v1",
        "os": "macos",
        "case_results": {"sample": "structured_pass"},
        "timestamp": "2026-12-27T00:00:00Z",
    }
    data.update(updates)
    path.write_text(json.dumps(data))
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--results-dir", str(results), str(path)],
        text=True,
        capture_output=True,
        check=False,
    )
    if expected is None:
        assert completed.returncode == 0, completed.stderr
        assert "OK:" in completed.stdout
    else:
        assert completed.returncode == 1, completed.stderr
        assert expected in completed.stdout
