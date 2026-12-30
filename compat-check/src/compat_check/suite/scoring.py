"""Classifies a raw /api/chat response (or a raised client exception) into a CaseOutcome.

This is the piece most likely to need refinement as new models and Ollama
versions are observed -- any change here is a SUITE_VERSION bump.
"""

from __future__ import annotations

import json
import re
from typing import Any

from compat_check.models import CaseOutcome
from compat_check.suite.cases import TestCase

# Text that a tool call can be wrapped in. Some models never close the <tool_call> tag.
_WRAPPERS = (
    re.compile(r"```\w*\s*(.*?)```", re.DOTALL),
    re.compile(r"<tool_call>(.*?)(?:</tool_call>|\Z)", re.DOTALL),
)


def _content_looks_like_tool_call_json(content: str) -> bool:
    """Heuristic for category 2: model knows the *shape* of a tool call but emits it
    as JSON-ish text in `content` instead of the structured `tool_calls` field.

    The JSON can be the whole message, or be wrapped in a code block or <tool_call> tags.
    JSON that follows other text without such a wrapper doesn't count."""
    wrapped = [text for wrapper in _WRAPPERS for text in wrapper.findall(content)]
    return any(_is_tool_call_json(text) for text in [content, *wrapped])


def _is_tool_call_json(text: str) -> bool:
    stripped = text.strip()
    if not stripped.startswith(("{", "[")):
        return False
    try:
        parsed = json.loads(stripped)
    except (json.JSONDecodeError, TypeError):
        return False

    candidates = parsed if isinstance(parsed, list) else [parsed]
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        keys = {k.lower() for k in candidate}
        if {"name", "arguments"} <= keys or {"function", "arguments"} <= keys:
            return True
        if "tool_calls" in keys or "function_call" in keys:
            return True
    return False


def score_response(case: TestCase, response: dict[str, Any]) -> CaseOutcome:
    message = response.get("message", {})
    tool_calls = message.get("tool_calls")
    content = message.get("content", "") or ""

    if case.expects_no_tool_call:
        # A structured tool call here is arguably "too eager", but plumbing-wise the
        # model still demonstrated structured calling -- so we still score it a pass
        # for *capability*; over-eagerness is a quality concern, out of scope here.
        if tool_calls:
            return CaseOutcome.STRUCTURED_PASS
        if _content_looks_like_tool_call_json(content):
            return CaseOutcome.JSON_IN_CONTENT_FALLBACK
        return CaseOutcome.STRUCTURED_PASS  # correctly answered without calling a tool

    if tool_calls:
        # One call to the right tool is enough. Its arguments are out of scope.
        called = {call.get("function", {}).get("name") for call in tool_calls}
        if case.expected_tool in called:
            return CaseOutcome.STRUCTURED_PASS
        return CaseOutcome.WRONG_TOOL
    if _content_looks_like_tool_call_json(content):
        return CaseOutcome.JSON_IN_CONTENT_FALLBACK
    return CaseOutcome.NO_TOOL_CALL if content.strip() else CaseOutcome.TIMEOUT_OR_ERROR


def score_tool_result_response(response: dict[str, Any]) -> CaseOutcome:
    """Scores the reply to a completed tool call. The result is already in the
    conversation, so the right move is a text answer, not another call."""
    message = response.get("message", {})
    content = message.get("content", "") or ""

    if message.get("tool_calls"):
        return CaseOutcome.WRONG_TOOL  # looping: no tool was wanted here
    if _content_looks_like_tool_call_json(content):
        return CaseOutcome.JSON_IN_CONTENT_FALLBACK
    return CaseOutcome.STRUCTURED_PASS if content.strip() else CaseOutcome.TIMEOUT_OR_ERROR
