"""Opt-in submission to the public registry.

Hard rule: the ONLY thing constructed and sent here is a SubmissionPayload
(see models.py), which is structurally incapable of holding a prompt or a raw
model output. Nothing in this module should ever import or touch case
prompts/messages/content -- if a future change makes that necessary, it is a
sign the privacy boundary is being violated and should be reconsidered, not
routed around.

After a successful submission, the CLI also reads the registry's public
GET /version to suggest an upgrade. That request carries no result data.

The prompt is shown every run, after results are already displayed -- never
before, never silently skipped, never persisted as a "don't ask again"
default. See https://anjallll.github.io/caniollama/privacy/ for the full data-handling explanation shown to
users.
"""

from __future__ import annotations

import re

import httpx
from rich.console import Console

from compat_check.config import settings
from compat_check.models import RunReport


def prompt_for_submission_consent(console: Console | None = None) -> bool:
    console = console or Console()
    console.print(
        "\n[bold]Share this result with the public caniollama registry?[/]\n"
        "Only this gets sent, nothing else: model name, quantization, Ollama "
        "version, suite version, OS, and pass/fail per test case.\n"
        "[dim]Prompts and model output are never sent. See https://anjallll.github.io/caniollama/privacy/[/]\n"
    )
    try:
        answer = console.input("Submit? [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def parse_retry_after_seconds(value: str | None) -> int | None:
    """Return a whole-number Retry-After delay in seconds, or None if absent/invalid.

    HTTP-date Retry-After values are deliberately treated as invalid: the CLI only
    renders whole seconds and never waits or retries on its own.
    """
    if value is None:
        return None
    text = value.strip()
    if not re.fullmatch(r"[0-9]{1,9}", text):
        return None
    return int(text)


async def submit_result(report: RunReport, base_url: str | None = None) -> tuple[int, str | None] | None:
    """Return the HTTP status code and Retry-After header, or None if no response.
    Network failure must never crash a local run."""

    payload = report.to_submission_payload()
    url = f"{(base_url or settings.registry_base_url).rstrip('/')}/submissions"

    try:
        async with httpx.AsyncClient(timeout=settings.submit_timeout_seconds) as client:
            resp = await client.post(url, json=payload.model_dump(mode="json"))
            return resp.status_code, resp.headers.get("retry-after")
    except (httpx.RequestError, httpx.InvalidURL):
        return None


async def fetch_registry_suite_version(base_url: str | None = None) -> str | None:
    """Returns the registry's current suite version, or None if it can't be read
    quickly. Never raises -- an upgrade hint must not affect a local run."""

    url = f"{(base_url or settings.registry_base_url).rstrip('/')}/version"
    try:
        async with httpx.AsyncClient(timeout=settings.version_check_timeout_seconds) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            body = resp.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None
    version = body.get("current_suite_version") if isinstance(body, dict) else None
    return version if isinstance(version, str) else None


def is_older_suite(local: str, current: str) -> bool:
    """Compares versions numerically, so 1.9.0 is older than 1.10.0. A version
    that isn't numeric can't be ordered, so it never counts as older."""

    if not all(re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,9}){0,9}", v) for v in (local, current)):
        return False
    older, newer = ([int(part) for part in v.split(".")] for v in (local, current))
    length = max(len(older), len(newer))
    return older + [0] * (length - len(older)) < newer + [0] * (length - len(newer))
