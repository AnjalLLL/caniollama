from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from compat_registry.rate_limit import RateLimiter


def test_limit_is_per_ip_and_expires_after_a_minute(monkeypatch):
    clock = Mock(return_value=100.0)
    monkeypatch.setattr("compat_registry.rate_limit.time.monotonic", clock)
    limiter = RateLimiter(max_per_minute=10)
    client = "192.0.2.1"

    for _ in range(10):
        limiter.check(client)
    with pytest.raises(HTTPException) as error:
        limiter.check(client)
    assert error.value.status_code == 429

    limiter.check("192.0.2.2")
    clock.return_value += 61
    limiter.check(client)
