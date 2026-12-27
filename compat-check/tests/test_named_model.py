import pytest
import respx
from typer.testing import CliRunner

from compat_check.cli import app


@pytest.mark.parametrize(
    ("model", "quantization"),
    [
        ("llama3.2", "Q4_K_M"),
        ("llama3.2:latest", "Q4_K_M"),
        ("localhost:5000/llama3.2", "Q5_K_M"),
        ("missing", "unknown"),
    ],
)
def test_named_model_reports_quantization(model, quantization):
    with respx.mock:
        respx.get("http://ollama.test/api/version").respond(json={"version": "0.6.2"})
        tags = respx.get("http://ollama.test/api/tags").respond(
            json={
                "models": [
                    {"name": "llama3.2:latest", "details": {"quantization_level": "Q4_K_M"}},
                    {
                        "name": "localhost:5000/llama3.2:latest",
                        "details": {"quantization_level": "Q5_K_M"},
                    },
                ]
            }
        )
        respx.post("http://ollama.test/api/chat").respond(
            json={"message": {"role": "assistant", "content": ""}}
        )
        result = CliRunner().invoke(
            app, ["check", model, "--ollama-url", "http://ollama.test", "--no-submit"]
        )

    assert result.exit_code == 0, result.output
    assert tags.called
    assert f"quant: {quantization}" in result.stdout


def test_named_model_keeps_running_when_tags_request_fails():
    with respx.mock:
        respx.get("http://ollama.test/api/version").respond(json={"version": "0.6.2"})
        respx.get("http://ollama.test/api/tags").respond(503)
        respx.post("http://ollama.test/api/chat").respond(
            json={"message": {"role": "assistant", "content": ""}}
        )
        result = CliRunner().invoke(
            app, ["check", "llama3.2", "--ollama-url", "http://ollama.test", "--no-submit"]
        )

    assert result.exit_code == 0, result.output
    assert "quant: unknown" in result.stdout


@pytest.mark.parametrize("timeout", ["0", "-1", "nan", "inf"])
def test_check_rejects_invalid_timeout(timeout):
    result = CliRunner().invoke(app, ["check", "--timeout", timeout])
    assert result.exit_code == 2
    assert "timeout" in result.output.lower()


def test_check_passes_timeout_to_client(monkeypatch):
    from compat_check import cli

    calls = []

    def client(**kwargs):
        calls.append(kwargs)
        return object()

    async def unanswered(_client):
        raise RuntimeError("offline fixture")

    monkeypatch.setattr(cli, "OllamaClient", client)
    monkeypatch.setattr(cli, "discover_ollama_version", unanswered)
    result = CliRunner().invoke(app, ["check", "--timeout", "75"])
    assert result.exit_code == 1
    assert calls[0]["timeout"] == 75
