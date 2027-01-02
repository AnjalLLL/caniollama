from __future__ import annotations

import asyncio
from typing import Annotated

import httpx
import typer
from rich.console import Console

from compat_check import __version__
from compat_check.config import settings
from compat_check.discovery import current_os, discover_models, discover_ollama_version
from compat_check.models import RunReport
from compat_check.ollama_client import OllamaClient, OllamaModelNotFound
from compat_check.report import render_report
from compat_check.submission import (
    fetch_registry_suite_version,
    is_older_suite,
    parse_retry_after_seconds,
    prompt_for_submission_consent,
    submit_result,
)
from compat_check.suite.runner import run_suite
from compat_check.suite.version import SUITE_VERSION

app = typer.Typer(
    name="caniollama",
    help="Does this local Ollama model actually support tool calling? Find out in seconds.",
    no_args_is_help=False,
)
console = Console()


@app.command()
def version() -> None:
    """Show the package and test-suite versions."""
    console.print(f"caniollama {__version__} (test suite {SUITE_VERSION})")


def _version_callback(value: bool) -> None:
    if value:
        version()
        raise typer.Exit()


@app.callback()
def main(
    show_version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the package and test-suite versions.",
    ),
) -> None:
    """Check local Ollama models for tool-calling compatibility."""


@app.command()
def check(
    models: Annotated[
        list[str] | None,
        typer.Argument(help="Models to test in order. Omit to test all pulled models."),
    ] = None,
    ollama_url: str = typer.Option(settings.ollama_base_url, help="Ollama base URL."),
    timeout: float = typer.Option(
        settings.request_timeout_seconds,
        "--timeout",
        min=0.0,
        help=(
            "Timeout in seconds for Ollama requests. Model loading gets at least "
            f"{settings.model_load_timeout_seconds:g} seconds."
        ),
    ),
    submit: bool = typer.Option(
        None,
        "--submit/--no-submit",
        help="Skip the interactive prompt: always/never submit. Default is to ask.",
    ),
    registry_url: str = typer.Option(settings.registry_base_url, help="Registry base URL."),
) -> None:
    """Run the compatibility test suite against the named models or all pulled models."""
    if not 0 < timeout < float("inf"):
        raise typer.BadParameter(
            "must be a finite number greater than zero", param_hint="--timeout"
        )
    asyncio.run(_check_async(models, ollama_url, submit, registry_url, timeout))


async def _check_async(
    models: list[str] | None,
    ollama_url: str,
    submit_flag: bool | None,
    registry_url: str,
    timeout: float,
) -> None:
    client = OllamaClient(base_url=ollama_url, timeout=timeout)

    try:
        ollama_version = await discover_ollama_version(client)
    except Exception as exc:
        console.print(f"[bold red]Could not reach Ollama at {ollama_url}: {exc}[/]")
        console.print("Start Ollama with ollama serve, or pass the server URL with --ollama-url.")
        raise typer.Exit(code=1) from exc

    targets: list[tuple[str, str | None]]
    if models:
        try:
            discovered = await discover_models(client)
        except (httpx.HTTPError, ValueError):
            discovered = []
        tags = {item.name: item.quantization for item in discovered}
        targets = []
        seen: set[str] = set()
        for model in models:
            # Only look for a tag in the final path component, where a port cannot appear.
            match_name = model if ":" in model.rsplit("/", 1)[-1] else f"{model}:latest"
            if match_name in seen:
                continue
            seen.add(match_name)
            targets.append((model, tags.get(model, tags.get(match_name))))
    else:
        try:
            discovered = await discover_models(client)
        except (httpx.HTTPError, ValueError) as exc:
            console.print(f"[bold red]Could not list Ollama models at {ollama_url}: {exc}[/]")
            raise typer.Exit(code=1) from exc
        if not discovered:
            console.print("[yellow]No locally pulled models found.[/]")
            console.print("Pull a model first: ollama pull qwen2.5:3b-instruct")
            raise typer.Exit(code=0)
        targets = []
        for item in discovered:
            if item.capabilities is not None and "completion" not in item.capabilities:
                console.print(
                    "Skipping", item.name, "because it has no completion capability.", markup=False
                )
                continue
            targets.append((item.name, item.quantization))
        if not targets:
            raise typer.Exit(code=0)

    any_missing = False
    checked_suite_version = False
    for target_name, target_quantization in targets:
        console.print(f"[dim]Loading {target_name}...[/]")
        try:
            await client.load_model(target_name)
            console.print(f"[dim]Running suite against {target_name}...[/]")
            results = await run_suite(client, target_name)
        except OllamaModelNotFound:
            console.print(
                f"[bold red]Model '{target_name}' not found.[/] "
                f"Pull it first: ollama pull {target_name}\n"
            )
            any_missing = True
            continue
        report = RunReport(
            model_name=target_name,
            model_quantization=target_quantization,
            ollama_version=ollama_version,
            suite_version=SUITE_VERSION,
            os_name=current_os(),
            results=results,
        )
        render_report(report, console)

        should_submit = submit_flag
        if should_submit is None:
            should_submit = prompt_for_submission_consent(console)
            # Let asyncio deliver cancellation requested by Ctrl+C during blocking input.
            await asyncio.sleep(0)

        if should_submit:
            submission_response = await submit_result(report, base_url=registry_url)
            if submission_response is None:
                status, retry_after = None, None
            else:
                status, retry_after = submission_response
            if status in (200, 201):
                console.print("[green]Submitted. Thanks for contributing to the registry![/]\n")
                if not checked_suite_version:
                    checked_suite_version = True
                    current = await fetch_registry_suite_version(registry_url)
                    if current and is_older_suite(SUITE_VERSION, current):
                        console.print(
                            f"[yellow]Your test suite ({SUITE_VERSION}) is older than the "
                            f"registry's ({current}).\nUpgrade caniollama to use it.[/]\n"
                        )
            elif status == 429:
                seconds = parse_retry_after_seconds(retry_after)
                if seconds is None:
                    console.print("[yellow]Submission failed -- HTTP 429; try again in a minute.[/]\n")
                else:
                    console.print(
                        f"[yellow]Submission failed -- HTTP 429; try again in {seconds} seconds.[/]\n"
                    )
            elif status is not None:
                console.print(f"[yellow]Submission failed -- registry returned HTTP {status}.[/]\n")
            else:
                console.print(
                    "[yellow]Submission failed -- registry may be unreachable. "
                    "Check the registry URL.[/]\n"
                )
        else:
            console.print("[dim]Not submitted.[/]\n")

    if any_missing:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
