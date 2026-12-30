import pytest

from compat_check.models import CaseOutcome
from compat_check.suite.cases import CASES
from compat_check.suite.scoring import score_response, score_tool_result_response

BASIC_CASE = next(c for c in CASES if c.case_id == "single_tool_basic")
MULTI_TOOL_CASE = next(c for c in CASES if c.case_id == "multi_tool_5x")
CONTROL_CASE = next(c for c in CASES if c.case_id == "no_tools_needed_control")


def test_structured_tool_call_scores_pass():
    response = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "get_weather", "arguments": {"city": "Tokyo"}}}
            ],
        }
    }
    assert score_response(BASIC_CASE, response) == CaseOutcome.STRUCTURED_PASS


def test_json_in_content_scores_fallback():
    response = {
        "message": {
            "role": "assistant",
            "content": '{"name": "get_weather", "arguments": {"city": "Tokyo"}}',
        }
    }
    assert score_response(BASIC_CASE, response) == CaseOutcome.JSON_IN_CONTENT_FALLBACK


def test_plain_text_with_no_tool_call_scores_error():
    response = {"message": {"role": "assistant", "content": ""}}
    assert score_response(BASIC_CASE, response) == CaseOutcome.TIMEOUT_OR_ERROR


def test_plain_prose_answer_scores_no_tool_call():
    response = {"message": {"role": "assistant", "content": "It's sunny in Tokyo today."}}
    assert score_response(BASIC_CASE, response) == CaseOutcome.NO_TOOL_CALL


@pytest.mark.parametrize(
    ("called", "expected"),
    [
        (["get_weather"], CaseOutcome.STRUCTURED_PASS),
        (["noop_tool_3"], CaseOutcome.WRONG_TOOL),
        (["noop_tool_3", "get_weather"], CaseOutcome.STRUCTURED_PASS),
    ],
)
def test_only_a_call_to_the_expected_tool_passes(called, expected):
    calls = [{"function": {"name": name, "arguments": {}}} for name in called]
    response = {"message": {"role": "assistant", "content": "", "tool_calls": calls}}
    assert score_response(MULTI_TOOL_CASE, response) == expected


def test_every_case_that_wants_a_call_names_a_tool_it_offers():
    for case in CASES:
        offered = {tool["function"]["name"] for tool in case.tools}
        assert case.expects_no_tool_call or case.expected_tool in offered


def test_control_case_correctly_skips_tool_call():
    response = {"message": {"role": "assistant", "content": "Bonjour !"}}
    assert score_response(CONTROL_CASE, response) == CaseOutcome.STRUCTURED_PASS


def test_control_case_still_passes_if_model_calls_tool_anyway():
    response = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "get_weather", "arguments": {"city": "?"}}}],
        }
    }
    assert score_response(CONTROL_CASE, response) == CaseOutcome.STRUCTURED_PASS


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"content": "It is cloudy, 8C in Oslo."}, CaseOutcome.STRUCTURED_PASS),
        (
            {"content": "", "tool_calls": [{"function": {"name": "get_weather", "arguments": {}}}]},
            CaseOutcome.WRONG_TOOL,
        ),
        (
            {"content": '{"name": "get_weather", "arguments": {"city": "Oslo"}}'},
            CaseOutcome.JSON_IN_CONTENT_FALLBACK,
        ),
        ({"content": " "}, CaseOutcome.TIMEOUT_OR_ERROR),
    ],
)
def test_reply_to_a_tool_result_has_its_own_rules(message, expected):
    assert score_tool_result_response({"message": message}) == expected


CALL = '{"name": "get_weather", "arguments": {"city": "Tokyo"}}'


@pytest.mark.parametrize(
    "content",
    [
        CALL,
        f"```json\n{CALL}\n```",
        f"```\n{CALL}\n```",
        f"```json {CALL}```",
        f"I'll look that up.\n\n```json\n{CALL}\n```\nOne moment.",
        f'```json\n{{"city": "Tokyo"}}\n```\n```json\n{CALL}\n```',
        f"<tool_call>\n{CALL}\n</tool_call>",
        f"<tool_call>{CALL}",
        f"Let me check.\n<tool_call>{CALL}</tool_call>",
        f"<tool_call>\n```json\n{CALL}\n```\n</tool_call>",
    ],
)
def test_wrapped_tool_call_scores_fallback_in_every_case(content):
    response = {"message": {"role": "assistant", "content": content}}
    assert score_response(BASIC_CASE, response) == CaseOutcome.JSON_IN_CONTENT_FALLBACK
    assert score_response(CONTROL_CASE, response) == CaseOutcome.JSON_IN_CONTENT_FALLBACK
    assert score_tool_result_response(response) == CaseOutcome.JSON_IN_CONTENT_FALLBACK


@pytest.mark.parametrize(
    "content",
    [
        f"Sure! {CALL}",
        '{"name": "get_weather", "parameters": {"city": "Tokyo"}}',
        '```json\n{"name": "get_weather", "parameters": {"city": "Tokyo"}}\n```',
        '```json\n{"city": "Oslo", "condition": "cloudy", "temp_c": 8}\n```',
        '```json\n{"name": "Oslo", "temp_c": 8}\n```',
        "```python\nget_weather(city='Tokyo')\n```",
        "The <tool_call> tag wraps a call.",
        "```json\n{broken\n```",
    ],
)
def test_other_json_and_code_is_a_normal_answer(content):
    response = {"message": {"role": "assistant", "content": content}}
    assert score_response(BASIC_CASE, response) == CaseOutcome.NO_TOOL_CALL
    assert score_response(CONTROL_CASE, response) == CaseOutcome.STRUCTURED_PASS
    assert score_tool_result_response(response) == CaseOutcome.STRUCTURED_PASS
