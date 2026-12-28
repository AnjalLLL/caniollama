import platform

import pytest

from compat_check.discovery import current_os


@pytest.mark.parametrize(
    ("system", "expected"),
    [
        ("Darwin", "macos"),
        ("Linux", "linux"),
        ("Windows", "windows"),
        ("FreeBSD", "other"),
        ("SunOS", "other"),
    ],
)
def test_current_os_reports_registry_values(monkeypatch, system, expected):
    monkeypatch.setattr(platform, "system", lambda: system)
    assert current_os() == expected
