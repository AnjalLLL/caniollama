from __future__ import annotations

import httpx
import pytest
import respx

from compat_check.models import CaseOutcome
from compat_check.ollama_client import OllamaClient, OllamaError
from compat_check.suite.runner import run_suite


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (
            httpx.Response(400, json={"error": '"nomic-embed-text" does not support chat'}),
            'HTTP 400: "nomic-embed-text" does not support chat',
        ),
        (httpx.Response(400, text="not JSON"), "HTTP 400"),
        (httpx.Response(400, json={"message": "missing error field"}), "HTTP 400"),
    ],
)
@respx.mock
async def test_chat_http_error_uses_safe_local_detail(
    response: httpx.Response, expected: str
) -> None:
    respx.post("http://ollama.test/api/chat").mock(return_value=response)
    client = OllamaClient(base_url="http://ollama.test", timeout=5.0)

    with pytest.raises(OllamaError) as raised:
        await client.chat("test-model", messages=[])

    assert str(raised.value) == expected


@pytest.mark.parametrize(
    ("error", "timeout", "expected"),
    [
        (httpx.ReadTimeout(""), 30.0, "timed out (limit: 30 s; see --timeout)"),
        (httpx.ConnectTimeout(""), 0.05, "timed out (limit: 0.05 s; see --timeout)"),
        (httpx.ReadTimeout("  "), 5.0, "timed out (limit: 5 s; see --timeout)"),
        (
            httpx.ConnectTimeout("connection timed out"),
            5.0,
            "timed out (limit: 5 s; see --timeout): connection timed out",
        ),
        (httpx.ConnectError(""), 5.0, "ConnectError"),
        (httpx.ConnectError("  "), 5.0, "ConnectError"),
        (httpx.ConnectError("connection refused"), 5.0, "connection refused"),
    ],
)
@respx.mock
async def test_chat_request_error_has_readable_detail(
    error: httpx.RequestError, timeout: float, expected: str
) -> None:
    chat = respx.post("http://ollama.test/api/chat").mock(side_effect=error)
    client = OllamaClient(base_url="http://ollama.test", timeout=timeout)

    with pytest.raises(OllamaError) as raised:
        await client.chat("test-model", messages=[])

    assert str(raised.value) == expected
    assert raised.value.__cause__ is error
    assert chat.calls[0].request.extensions["timeout"]["read"] == timeout


@respx.mock
async def test_run_suite_retains_timeout_hint_for_long_request_error() -> None:
    detail = "slow response " * 20
    chat = respx.post("http://ollama.test/api/chat").mock(side_effect=httpx.ReadTimeout(detail))
    client = OllamaClient(base_url="http://ollama.test", timeout=0.05)

    results = await run_suite(client, "test-model")

    expected = f"timed out (limit: 0.05 s; see --timeout): {detail}"[:200]
    assert len(results) == chat.call_count == 4
    assert all(result.outcome == CaseOutcome.TIMEOUT_OR_ERROR for result in results)
    assert len(expected) == 200
    assert all(result.detail == expected for result in results)


@pytest.mark.parametrize("message", [None, "hello", ["hello"]])
@respx.mock
async def test_chat_rejects_non_object_message(message: object) -> None:
    respx.post("http://ollama.test/api/chat").mock(
        return_value=httpx.Response(200, json={"message": message})
    )
    client = OllamaClient(base_url="http://ollama.test", timeout=5.0)

    with pytest.raises(OllamaError, match="message must be a JSON object"):
        await client.chat("test-model", messages=[])
