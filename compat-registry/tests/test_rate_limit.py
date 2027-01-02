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
    assert error.value.headers == {"Retry-After": "60"}

    limiter.check("192.0.2.2")
    clock.return_value += 61
    limiter.check(client)


def test_retry_after_uses_oldest_hit(monkeypatch):
    clock = Mock(return_value=100.0)
    monkeypatch.setattr("compat_registry.rate_limit.time.monotonic", clock)
    limiter = RateLimiter(max_per_minute=2)
    client = "192.0.2.1"
    limiter.check(client)
    clock.return_value = 110.0
    limiter.check(client)

    for now, expected in [(120.25, "40"), (159.5, "1"), (160.0, "1")]:
        clock.return_value = now
        with pytest.raises(HTTPException) as error:
            limiter.check(client)
        assert error.value.status_code == 429
        assert error.value.headers == {"Retry-After": expected}

    clock.return_value = 160.25
    limiter.check(client)
    with pytest.raises(HTTPException) as error:
        limiter.check(client)
    assert error.value.headers == {"Retry-After": "10"}


@pytest.mark.parametrize("limit", [0, -1])
def test_retry_after_with_no_allowed_submissions(limit):
    limiter = RateLimiter(max_per_minute=limit)
    with pytest.raises(HTTPException) as error:
        limiter.check("192.0.2.1")
    assert error.value.status_code == 429
    assert error.value.headers == {"Retry-After": "60"}
