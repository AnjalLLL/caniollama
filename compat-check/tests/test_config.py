import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("name", ["CANIOLLAMA_TIMEOUT", "CANIOLLAMA_SUBMIT_TIMEOUT"])
@pytest.mark.parametrize("value", ["abc", "0", "-1", "nan", "inf"])
def test_invalid_timeout_has_one_line_diagnostic(name, value):
    result = subprocess.run(
        [sys.executable, "-m", "compat_check", "--version"],
        env={**os.environ, name: value},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stderr.splitlines() == [f"{name} must be a positive finite number"]


def test_positive_timeouts_are_used():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from compat_check.config import settings; "
                "print(settings.request_timeout_seconds, settings.submit_timeout_seconds)"
            ),
        ],
        env={**os.environ, "CANIOLLAMA_TIMEOUT": "2.5", "CANIOLLAMA_SUBMIT_TIMEOUT": "4"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "2.5 4.0"
