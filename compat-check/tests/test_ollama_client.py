from __future__ import annotations

import httpx
import pytest
import respx

from compat_check.ollama_client import OllamaClient, OllamaError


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
