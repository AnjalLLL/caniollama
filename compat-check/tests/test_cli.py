import asyncio
import json
from unittest.mock import patch

import httpx
import pytest
import respx
from typer.testing import CliRunner

from compat_check.cli import _check_async, app
from compat_check.suite.version import SUITE_VERSION

runner = CliRunner()


def test_version_command_runs():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "caniollama" in result.stdout


def test_version_flag_matches_version_command():
    command = runner.invoke(app, ["version"])
    flag = runner.invoke(app, ["--version"])
    assert command.exit_code == flag.exit_code == 0
    assert flag.stdout == command.stdout


def test_check_fails_cleanly_when_ollama_unreachable() -> None:
    with respx.mock as router:
        version = router.get(f"{OLLAMA_URL}/api/version").mock(
            side_effect=httpx.ConnectError("no route")
        )
        result = runner.invoke(app, ["check", "--ollama-url", OLLAMA_URL])

    assert version.called
    assert result.exit_code == 1, result.output
    assert f"Could not reach Ollama at {OLLAMA_URL}" in result.output
    assert "no route" in result.output
    assert "ollama serve" in result.output
    assert "--ollama-url" in result.output


OLLAMA_URL = "http://ollama.test"
REGISTRY_URL = "http://registry.test"
MODELS = ["llama3.2:latest", "qwen2.5:latest"]


def mock_ollama(router, models):
    router.get(f"{OLLAMA_URL}/api/version").respond(json={"version": "0.6.2"})
    router.get(f"{OLLAMA_URL}/api/tags").respond(
        json={"models": [{"name": model} for model in models]}
    )
    router.post(f"{OLLAMA_URL}/api/generate").respond(json={"done": True})
    return router.post(f"{OLLAMA_URL}/api/chat").respond(
        json={"message": {"role": "assistant", "content": ""}}
    )


@pytest.mark.parametrize(("timeout", "load_timeout"), [(20, 120), (180, 180)])
def test_check_loads_model_outside_first_case_latency(timeout, load_timeout):
    with respx.mock as router, patch("compat_check.suite.runner.time") as clock:
        clock.monotonic.return_value = 0

        def load(request):
            assert not chats.called
            clock.monotonic.return_value += 45
            return httpx.Response(200, json={"done": True})

        def chat(request):
            clock.monotonic.return_value += 0.625
            return httpx.Response(200, json={"message": {"role": "assistant", "content": ""}})

        chats = mock_ollama(router, MODELS).mock(side_effect=chat)
        loads = router.post(f"{OLLAMA_URL}/api/generate").mock(side_effect=load)
        with patch("compat_check.cli.render_report") as render:
            args = ["check", MODELS[0], "--ollama-url", OLLAMA_URL, "--no-submit"]
            result = runner.invoke(app, [*args, "--timeout", str(timeout)])

    assert result.exit_code == 0, result.output
    assert f"Loading {MODELS[0]}" in result.output
    assert loads.call_count == 1
    request = loads.calls[0].request
    assert json.loads(request.content) == {"model": MODELS[0]}
    assert request.extensions["timeout"]["read"] == load_timeout
    assert request.extensions["timeout"]["connect"] == timeout
    assert chats.calls[0].request.extensions["timeout"]["read"] == timeout
    assert render.call_args.args[0].results[0].latency_ms == 625


@pytest.mark.parametrize("error", [httpx.ReadTimeout("slow load"), httpx.Response(503)])
def test_check_still_scores_cases_after_load_error(error):
    with respx.mock as router, patch("compat_check.cli.render_report") as render:
        chat = mock_ollama(router, MODELS).respond(503)
        load = router.post(f"{OLLAMA_URL}/api/generate").mock(side_effect=[error])
        result = runner.invoke(app, ["check", MODELS[0], "--ollama-url", OLLAMA_URL, "--no-submit"])

    assert result.exit_code == 0, result.output
    assert load.called and chat.called
    assert render.call_args.args[0].results[0].detail == "HTTP 503"


@pytest.mark.parametrize(
    ("flags", "answers", "response", "submitted", "message"),
    [
        (["--no-submit"], "", 201, [], "Not submitted."),
        (["--submit"], "", 201, MODELS, "Submitted."),
        (["--submit"], "", 200, MODELS, "Submitted."),
        ([], "y\ny\n", 201, MODELS, "Submitted."),
        ([], "yes\nno\n", 201, MODELS[:1], "Not submitted."),
        pytest.param([], "", 201, [], "Not submitted.", id="eof"),
        pytest.param([], "yes\n", 201, MODELS[:1], "Not submitted.", id="eof-after-yes"),
        ([], "\n\n", 201, [], "Not submitted."),
        (["--submit"], "", 503, MODELS, "Submission failed"),
    ],
)
def test_check_submission_consent(flags, answers, response, submitted, message):
    with respx.mock(assert_all_called=False) as router:
        chat = mock_ollama(router, MODELS)
        registry = router.post(f"{REGISTRY_URL}/submissions").respond(response)
        version = router.get(f"{REGISTRY_URL}/version").respond(
            json={"current_suite_version": SUITE_VERSION}
        )
        result = runner.invoke(
            app,
            ["check", "--ollama-url", OLLAMA_URL, "--registry-url", REGISTRY_URL, *flags],
            input=answers,
        )

    assert result.exit_code == 0, result.output
    assert {json.loads(call.request.content)["model"] for call in chat.calls} == set(MODELS)
    assert result.output.count("cases passed.") == len(MODELS)
    assert message in result.output
    assert [json.loads(call.request.content)["model_name"] for call in registry.calls] == submitted
    # Asked at most once, and only after something was submitted.
    assert version.call_count == (1 if response in (200, 201) and submitted else 0)
    assert "Upgrade caniollama" not in result.output


@pytest.mark.parametrize("answer", [None, "yes"], ids=["eof", "yes"])
async def test_check_honors_cancellation_during_consent(answer: str | None) -> None:
    def interrupt_input(prompt: str) -> str:
        task = asyncio.current_task()
        assert task is not None
        task.cancel()
        if answer is None:
            raise EOFError
        return answer

    with respx.mock(assert_all_called=False) as router:
        mock_ollama(router, MODELS)
        loads = router.post(f"{OLLAMA_URL}/api/generate").respond(json={"done": True})
        registry = router.post(f"{REGISTRY_URL}/submissions").respond(201)
        router.get(f"{REGISTRY_URL}/version").respond(json={"current_suite_version": SUITE_VERSION})
        with patch("compat_check.cli.console.input", side_effect=interrupt_input):
            check = asyncio.create_task(_check_async(None, OLLAMA_URL, None, REGISTRY_URL, 30))
            with pytest.raises(asyncio.CancelledError):
                await check

    assert not registry.called
    assert loads.call_count == 1


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (httpx.Response(429), "try again in a minute"),
        (httpx.Response(422), "HTTP 422"),
        (httpx.Response(503), "HTTP 503"),
        (httpx.ConnectError("no route"), "registry may be unreachable"),
        (httpx.ReadTimeout(""), "registry may be unreachable"),
    ],
)
def test_check_reports_submission_failure_without_changing_exit_code(reply, message):
    with respx.mock(assert_all_called=False) as router:
        mock_ollama(router, MODELS)
        registry = router.post(f"{REGISTRY_URL}/submissions").mock(side_effect=[reply])
        version = router.get(f"{REGISTRY_URL}/version").respond(200)
        result = runner.invoke(
            app,
            [
                "check",
                MODELS[0],
                "--ollama-url",
                OLLAMA_URL,
                "--registry-url",
                REGISTRY_URL,
                "--submit",
            ],
        )
    assert result.exit_code == 0, result.output
    assert message in result.output
    assert registry.call_count == 1
    assert not version.called
    assert "Submitted." not in result.output


def test_check_continues_after_a_failed_submission():
    with respx.mock(assert_all_called=False) as router:
        mock_ollama(router, MODELS)
        registry = router.post(f"{REGISTRY_URL}/submissions").mock(
            side_effect=[httpx.Response(429), httpx.Response(201)]
        )
        version = router.get(f"{REGISTRY_URL}/version").respond(
            json={"current_suite_version": SUITE_VERSION}
        )
        result = runner.invoke(
            app, ["check", "--ollama-url", OLLAMA_URL, "--registry-url", REGISTRY_URL, "--submit"]
        )
    assert result.exit_code == 0, result.output
    assert "HTTP 429" in result.output
    assert result.output.count("Submitted.") == 1
    assert [json.loads(call.request.content)["model_name"] for call in registry.calls] == MODELS
    assert version.call_count == 1


@pytest.mark.parametrize(
    ("reply", "hint"),
    [
        ({"json": {"current_suite_version": "999.0.0"}}, True),
        ({"json": {"current_suite_version": SUITE_VERSION}}, False),
        ({"json": {"current_suite_version": "0.9.0"}}, False),
        ({"json": {"current_suite_version": None}}, False),
        ({"json": ["999.0.0"]}, False),
        ({"text": "<html>"}, False),
        ({"status_code": 503}, False),
    ],
)
def test_check_suggests_an_upgrade_only_for_an_older_suite(reply, hint):
    result = submit_with_version_route(lambda route: route.respond(**reply))
    assert ("Upgrade caniollama" in result.output) is hint


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_check_ignores_an_unreachable_version_endpoint(error):
    result = submit_with_version_route(lambda route: route.mock(side_effect=error("down")))
    assert "Upgrade caniollama" not in result.output


def submit_with_version_route(configure):
    with respx.mock(assert_all_called=False) as router:
        mock_ollama(router, MODELS)
        router.post(f"{REGISTRY_URL}/submissions").respond(201)
        configure(router.get(f"{REGISTRY_URL}/version"))
        result = runner.invoke(
            app, ["check", "--ollama-url", OLLAMA_URL, "--registry-url", REGISTRY_URL, "--submit"]
        )
    assert result.exit_code == 0, result.output
    assert result.output.count("Submitted.") == len(MODELS)
    return result


def test_check_exits_cleanly_with_no_pulled_models():
    with respx.mock(assert_all_called=False) as router:
        chat = mock_ollama(router, [])
        registry = router.post(f"{REGISTRY_URL}/submissions").respond(201)
        result = runner.invoke(
            app, ["check", "--ollama-url", OLLAMA_URL, "--registry-url", REGISTRY_URL, "--submit"]
        )

    assert result.exit_code == 0, result.output
    assert "No locally pulled models found" in result.output
    assert "ollama pull qwen2.5:3b-instruct" in result.output
    assert not chat.called
    assert not registry.called


@pytest.mark.parametrize("missing", [False, True])
def test_check_named_models_once_in_order(missing):
    names = ["qwen2.5:latest", "llama3.2", "qwen2.5:latest", "llama3.2:latest"]
    if missing:
        names.insert(1, "absent")

    events = []

    def load(request):
        model = json.loads(request.content)["model"]
        events.append(("load", model))
        if model == "absent":
            return httpx.Response(404, json={"error": "model 'absent' not found"})
        return httpx.Response(200, json={"done": True})

    def rendered(report, console):
        events.append(("report", report.model_name))

    with respx.mock as router, patch("compat_check.cli.render_report", side_effect=rendered):
        mock_ollama(router, MODELS)
        router.post(f"{OLLAMA_URL}/api/generate").mock(side_effect=load)
        result = runner.invoke(app, ["check", *names, "--ollama-url", OLLAMA_URL, "--no-submit"])

    assert result.exit_code == (1 if missing else 0), result.output
    expected = [("load", "qwen2.5:latest"), ("report", "qwen2.5:latest")]
    if missing:
        assert "ollama pull absent" in result.output
        expected.append(("load", "absent"))
    assert events == [*expected, ("load", "llama3.2"), ("report", "llama3.2")]


@pytest.mark.parametrize("args", [["llama3.3"], []])
@pytest.mark.parametrize("endpoint", ["generate", "chat"])
def test_check_never_scores_or_submits_a_missing_model(args, endpoint):
    with respx.mock(assert_all_called=False) as router:
        chat = mock_ollama(router, MODELS)
        router.post(f"{OLLAMA_URL}/api/{endpoint}").respond(
            404, json={"error": "model 'llama3.3' not found"}
        )
        registry = router.post(f"{REGISTRY_URL}/submissions").respond(201)
        result = runner.invoke(
            app,
            [
                "check",
                *args,
                "--submit",
                "--ollama-url",
                OLLAMA_URL,
                "--registry-url",
                REGISTRY_URL,
            ],
        )

    assert result.exit_code == 1
    if endpoint == "generate":
        assert not chat.called
    assert f"ollama pull {args[0] if args else MODELS[-1]}" in result.output
    assert "rejected by backend" not in result.output
    assert not registry.called


def test_check_exits_cleanly_when_ollama_cannot_list_models():
    with respx.mock:
        respx.get(f"{OLLAMA_URL}/api/version").respond(json={"version": "0.6.2"})
        respx.get(f"{OLLAMA_URL}/api/tags").respond(503)
        result = runner.invoke(app, ["check", "--ollama-url", OLLAMA_URL, "--no-submit"])

    assert result.exit_code == 1, result.output
    assert "Could not list Ollama models" in result.output
    assert "Traceback" not in result.output


@pytest.mark.parametrize("payload", [[], {"models": None}, {"models": [None]}])
@pytest.mark.parametrize("explicit_model", [False, True])
def test_check_handles_invalid_model_list(payload, explicit_model):
    with respx.mock as router:
        router.get(f"{OLLAMA_URL}/api/version").respond(json={"version": "0.6.2"})
        router.get(f"{OLLAMA_URL}/api/tags").respond(json=payload)
        router.post(f"{OLLAMA_URL}/api/generate").respond(json={"done": True})
        router.post(f"{OLLAMA_URL}/api/chat").respond(
            json={"message": {"role": "assistant", "content": "ok"}}
        )
        args = [MODELS[0]] if explicit_model else []
        result = runner.invoke(app, ["check", *args, "--ollama-url", OLLAMA_URL, "--no-submit"])
    if explicit_model:
        assert result.exit_code == 0, result.output
    else:
        assert result.exit_code == 1, result.output
        assert "Could not list Ollama models" in result.output
    assert "Traceback" not in result.output


@pytest.mark.parametrize("detail", ["", "slow response " * 20])
def test_check_shows_timeout_limit_in_results_table(detail):
    with respx.mock as router:
        chat = mock_ollama(router, MODELS).mock(side_effect=httpx.ReadTimeout(detail))
        result = runner.invoke(
            app,
            ["check", MODELS[0], "--ollama-url", OLLAMA_URL, "--timeout", "0.05", "--no-submit"],
            env={"COLUMNS": "160"},
        )

    assert result.exit_code == 0, result.output
    assert chat.call_count == 4
    assert "error / timeout" in result.output
    assert "timed out (limit: 0.05 s; see --timeout)" in result.output
    assert "0/4 cases passed" in result.output


def test_bad_registry_url_preserves_local_result():
    with respx.mock(assert_all_called=False) as router:
        mock_ollama(router, MODELS)
        result = runner.invoke(
            app,
            [
                "check",
                MODELS[0],
                "--ollama-url",
                OLLAMA_URL,
                "--submit",
                "--registry-url",
                "http://localhost:abc",
            ],
        )
    assert result.exit_code == 0
    assert "Submission failed" in result.output
    assert "registry URL" in result.output
