"""Thin async client around the local Ollama HTTP API. No third-party ollama SDK dependency
by design -- keeps this package's dependency footprint minimal, per the "installs in seconds"
requirement."""

from __future__ import annotations

from typing import Any

import httpx

from compat_check.config import settings


class OllamaError(Exception):
    """Raised for connection failures or unexpected non-tool-related errors."""


class OllamaModelNotFound(Exception):
    """Raised when the model isn't pulled. Not a compatibility result, so it must not be
    scored or submitted; deliberately not an OllamaError, which the runner scores."""


class OllamaRejected(Exception):
    """Raised when Ollama returns a 400 specifically because `tools` was included
    (compatibility category 3: the backend refuses the request outright)."""

    def __init__(self, status_code: int, body: str):
        self.status_code = status_code
        self.body = body
        super().__init__(f"Ollama rejected request with tools: HTTP {status_code}")


class OllamaClient:
    def __init__(self, base_url: str | None = None, timeout: float | None = None):
        self.base_url = base_url or settings.ollama_base_url
        self.timeout = timeout or settings.request_timeout_seconds

    async def list_models(self) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
            resp = await client.get("/api/tags")
            resp.raise_for_status()
            try:
                body = resp.json()
            except ValueError as exc:
                raise OllamaError("Ollama model list contained invalid JSON") from exc
            if not isinstance(body, dict) or not isinstance(body.get("models", []), list):
                raise OllamaError("Ollama model list must contain a models array")
            models = body.get("models", [])
            if any(
                not isinstance(model, dict)
                or (model.get("details") is not None and not isinstance(model["details"], dict))
                for model in models
            ):
                raise OllamaError("Ollama model list entries must be objects with valid details")
            return models

    async def version(self) -> str:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
            resp = await client.get("/api/version")
            resp.raise_for_status()
            return resp.json().get("version", "unknown")

    async def load_model(self, model: str) -> None:
        """Ask Ollama to load the model without generating a response.

        Only a missing model should skip the suite. Let the cases report other failures.
        """
        timeout = httpx.Timeout(
            self.timeout, read=max(self.timeout, settings.model_load_timeout_seconds)
        )
        async with httpx.AsyncClient(base_url=self.base_url, timeout=timeout) as client:
            try:
                resp = await client.post("/api/generate", json={"model": model})
            except httpx.RequestError:
                return
            if resp.status_code == 404:
                raise OllamaModelNotFound(model)

    async def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """POST /api/chat. Raises OllamaRejected if the backend 400s specifically because
        `tools` was included -- that's compatibility category 3, a signal we want to catch
        distinctly from a generic connection error. Raises OllamaModelNotFound on a 404."""

        payload: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
        if tools:
            payload["tools"] = tools

        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
            try:
                resp = await client.post("/api/chat", json=payload)
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                status, body = exc.response.status_code, exc.response.text
                if status == 404:
                    raise OllamaModelNotFound(model) from exc
                # Ollama also 400s for other reasons, e.g. "does not support chat" (embedding models).
                if tools and status == 400 and "does not support tools" in body:
                    raise OllamaRejected(status, body) from exc
                try:
                    error_body = exc.response.json()
                except ValueError:
                    error_body = None
                detail = error_body.get("error") if isinstance(error_body, dict) else None
                message = (
                    f"HTTP {status}: {detail}"
                    if isinstance(detail, str) and detail.strip()
                    else f"HTTP {status}"
                )
                raise OllamaError(message) from exc
            except httpx.TimeoutException as exc:
                detail = str(exc)
                # Keep the hint visible even if the test result truncates the detail.
                message = f"timed out (limit: {self.timeout:g} s; see --timeout)"
                if detail.strip():
                    message += f": {detail}"
                raise OllamaError(message) from exc
            except httpx.RequestError as exc:
                detail = str(exc)
                raise OllamaError(detail if detail.strip() else type(exc).__name__) from exc

        try:
            body = resp.json()
        except ValueError as exc:
            raise OllamaError("Ollama chat response contained invalid JSON") from exc
        if not isinstance(body, dict):
            raise OllamaError("Ollama chat response must be a JSON object")
        if "message" in body and not isinstance(body["message"], dict):
            raise OllamaError("Ollama chat response message must be a JSON object")
        return body
