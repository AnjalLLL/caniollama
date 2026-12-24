"""Tests for suite runner using mocked Ollama responses.

Covers the paths described in issue #6: structured tool_calls, JSON-in-content
fallback, backend rejection (HTTP 400), and timeout/connection errors.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from compat_check.models import CaseOutcome
from compat_check.ollama_client import OllamaClient
from compat_check.suite.cases import CASES
from compat_check.suite.runner import _run_case, run_suite


@pytest.fixture
def client() -> OllamaClient:
    return OllamaClient(base_url="http://ollama.test", timeout=5.0)


@respx.mock
async def test_run_suite_structured_tool_calls(client: OllamaClient) -> None:
    """A proper tool_calls response should yield STRUCTURED_PASS for relevant cases."""
    respx.post("http://ollama.test/api/chat").mock(
        return_value=httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "get_weather",
                                "arguments": {"city": "Tokyo"},
                            }
                        }
                    ],
                }
            },
        )
    )

    results = await run_suite(client, "test-model")

    # At least the basic single-tool and multi-tool cases should pass structured.
    outcomes = {r.case_id: r.outcome for r in results}
    assert outcomes.get("single_tool_basic") == CaseOutcome.STRUCTURED_PASS
    assert outcomes.get("multi_tool_5x") == CaseOutcome.STRUCTURED_PASS
    assert all(r.latency_ms is not None and r.latency_ms >= 0 for r in results)


@respx.mock
async def test_run_suite_json_in_content_fallback(client: OllamaClient) -> None:
    """JSON tool call emitted in content (no tool_calls field) should be JSON_IN_CONTENT_FALLBACK."""
    respx.post("http://ollama.test/api/chat").mock(
        return_value=httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": '{"name": "get_weather", "arguments": {"city": "Tokyo"}}',
                }
            },
        )
    )

    results = await run_suite(client, "test-model")
    outcomes = {r.case_id: r.outcome for r in results}
    assert outcomes.get("single_tool_basic") == CaseOutcome.JSON_IN_CONTENT_FALLBACK


@respx.mock
async def test_run_suite_rejected_by_backend(client: OllamaClient) -> None:
    """HTTP 400 when tools are present should map to REJECTED_BY_BACKEND."""
    respx.post("http://ollama.test/api/chat").mock(
        return_value=httpx.Response(400, text="model does not support tools")
    )

    results = await run_suite(client, "test-model")
    outcomes = {r.case_id: r.outcome for r in results}
    assert outcomes.get("single_tool_basic") == CaseOutcome.REJECTED_BY_BACKEND
    assert any(r.detail and "HTTP 400" in r.detail for r in results)


@respx.mock
async def test_run_suite_timeout_or_error(client: OllamaClient) -> None:
    """Connection/timeout errors should map to TIMEOUT_OR_ERROR without aborting the suite."""
    respx.post("http://ollama.test/api/chat").mock(
        side_effect=httpx.ConnectTimeout("connection timed out")
    )

    results = await run_suite(client, "test-model")
    outcomes = {r.case_id: r.outcome for r in results}
    assert outcomes.get("single_tool_basic") == CaseOutcome.TIMEOUT_OR_ERROR
    # Suite continues for all cases
    assert len(results) == 4
    assert all(r.outcome == CaseOutcome.TIMEOUT_OR_ERROR for r in results)


@respx.mock
async def test_run_suite_other_http_400_is_not_a_tools_rejection(client: OllamaClient) -> None:
    """Embedding models 400 because they can't chat at all, not because of tools."""
    respx.post("http://ollama.test/api/chat").respond(
        400, json={"error": '"nomic-embed-text" does not support chat'}
    )

    results = await run_suite(client, "nomic-embed-text")
    assert {r.outcome for r in results} == {CaseOutcome.TIMEOUT_OR_ERROR}


@respx.mock
async def test_run_suite_keeps_going_after_invalid_chat_json(client: OllamaClient) -> None:
    valid = httpx.Response(200, json={"message": {"role": "assistant", "content": ""}})
    chat = respx.post("http://ollama.test/api/chat").mock(
        side_effect=[httpx.Response(200, text="<html>Temporarily unavailable</html>"), *([valid] * 6)]
    )

    results = await run_suite(client, "test-model")

    assert len(results) == 4
    assert results[0].outcome == CaseOutcome.TIMEOUT_OR_ERROR
    assert "invalid JSON" in (results[0].detail or "")
    assert chat.call_count >= len(results)


TOOL_CALL = {
    "role": "assistant",
    "content": "",
    "tool_calls": [{"function": {"name": "get_weather", "arguments": {"city": "Oslo"}}}],
}
JSON_CALL = {
    "role": "assistant",
    "content": '{"name": "get_weather", "arguments": {"city": "Oslo"}}',
}
OTHER_CALL = {
    "role": "assistant",
    "content": "",
    "tool_calls": [{"function": {"name": "get_forecast", "arguments": {}}}],
}
ANSWER = {"role": "assistant", "content": "It is cloudy, 8C in Oslo."}


@pytest.mark.parametrize(
    ("second", "expected"),
    [
        (ANSWER, CaseOutcome.STRUCTURED_PASS),
        (TOOL_CALL, CaseOutcome.WRONG_TOOL),
        (JSON_CALL, CaseOutcome.JSON_IN_CONTENT_FALLBACK),
    ],
)
@respx.mock
async def test_multiturn_case_scores_the_reply_to_the_tool_result(
    client: OllamaClient, second: dict, expected: CaseOutcome
) -> None:
    case = next(c for c in CASES if c.case_id == "multiturn_tool_result")
    chat = respx.post("http://ollama.test/api/chat").mock(
        side_effect=[httpx.Response(200, json={"message": m}) for m in (TOOL_CALL, second)]
    )

    result = await _run_case(client, "test-model", case)

    assert result.outcome == expected
    assert bool(result.detail) is (second is TOOL_CALL)
    sent = json.loads(chat.calls[1].request.content)["messages"]
    assert sent == [*case.messages, TOOL_CALL, case.multiturn_followup]


@pytest.mark.parametrize(
    ("first", "expected"),
    [
        (JSON_CALL, CaseOutcome.JSON_IN_CONTENT_FALLBACK),
        (ANSWER, CaseOutcome.NO_TOOL_CALL),
        (OTHER_CALL, CaseOutcome.WRONG_TOOL),
    ],
)
@respx.mock
async def test_multiturn_case_sends_no_tool_result_without_a_first_call(
    client: OllamaClient, first: dict, expected: CaseOutcome
) -> None:
    case = next(c for c in CASES if c.case_id == "multiturn_tool_result")
    chat = respx.post("http://ollama.test/api/chat").respond(json={"message": first})

    result = await _run_case(client, "test-model", case)

    assert chat.call_count == 1
    assert result.outcome == expected
