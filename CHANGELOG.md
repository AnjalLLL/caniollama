# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]
### Changed
- Landing page: the registry lookup now shows how each test case's reports split across outcomes, for example `33%  (1 structured pass, 2 json fallback)`. Older registries without outcome counts keep showing just the pass rate.

### Fixed
- Landing page: narrow grid columns to `minmax(0, 1fr)` so code blocks scroll inside their own box instead of widening the page on very small screens.

### Added
- Registry: rate-limited submissions return a `Retry-After` header indicating how many seconds to wait.
- CLI: `check --submit` now shows the wait time from `Retry-After` on HTTP 429 (for example `try again in 12 seconds.`), falling back to `try again in a minute` when the header is missing or invalid (#127).

## [0.1.11] - 2026-12-30
### Added
- CLI: `caniollama check` accepts multiple model names and checks each once, in order.

### Changed
- CLI: if Ollama can't be reached or has no models, `caniollama check` says what to do next.

### Fixed
- CLI: if input ends at the submission prompt, `check` keeps that result local and continues checking the remaining models.
- CLI: a chat response whose `message` is not an object is reported as an error for that case instead of crashing the run.
- CLI: a malformed registry URL is reported as a failed submission instead of crashing after the tests ran.

## [0.1.10] - 2026-12-30
### Added
- `GET /models/{model_name}` now returns outcome counts alongside each test case's pass rate.

### Changed
- The landing page looks models up in the public registry and shows the test suite version of the results.

### Fixed
- Test suite 1.2.0: a tool call written as JSON inside a code block or `<tool_call>` tags is reported as `json_fallback` instead of `no_tool_call`.
- CLI: failed registry submissions now distinguish rate limits, other HTTP errors and connectivity problems without failing the local check.
- CLI: invalid request or submission timeouts now name the offending variable without a traceback.
- CLI: test timeouts show the configured limit and other request errors always have a detail.
- Registry: `GET /models` now chooses the same suite version as the default model summary, so a future version cannot hide a supported one.
- Docs: the home page, privacy page and landing page now list all six test outcomes, including `wrong_tool` and `no_tool_call`.
- Docs: the installation guide no longer points to a registry image tag that was never published, and the cross-platform page matches the current model discovery and CI Python versions.

## [0.1.9] - 2026-12-28
### Added
- `caniollama check --timeout` sets the time limit for each Ollama request, in seconds.
### Changed
- `caniollama check` without a model name skips models that can't chat, such as embedding models, if Ollama reports what they can do.
- The summary line now says "cases passed", because not every passed case is a tool call.
- `caniollama check` now loads each model before timing the first case, so a slow start no longer counts against that case's timeout or latency.
- Registry: with SQLite or Postgres, `GET /models` and `GET /stats` count reports in SQL instead of loading every submission, and database calls no longer hold up other requests.
- Registry: `POST /submissions` accepts only `linux`, `macos`, `windows` or `other` for `os`. The CLI reports `other` on systems it does not recognise (such as FreeBSD). Records stored before this change stay readable.
### Fixed
- The results table shows Ollama's own error message instead of a long generic one.
- Registry: with file storage, `GET /models/{model_name}` no longer includes reports for models with a similar name, such as `a/b:c` and `a:b/c`.
- PR submissions now require a valid timestamp, a non-empty set of case results, and the matching model directory.

## [0.1.8] - 2026-12-27
### Added
- After a successful submission, `caniollama check` suggests an upgrade if the registry uses a newer test suite.
### Changed
- Registry: `GET /models/{model_name}` covers one test suite version instead of mixing them. It defaults to the newest one that isn't newer than the registry's own, accepts `?suite_version=` and returns `suite_version`.
### Fixed
- The file registry now counts reports submitted by pull request without an `id` and warns when it skips an unreadable or invalid file.
- Test suite 1.1.0: `multiturn_tool_result` passes a plain-text answer to the tool result and no longer passes a repeated tool call. The tool result is sent only if the model called the tool first.
- Test suite 1.1.0: calling only irrelevant tools is reported as `wrong_tool` instead of a pass, and plain text where a call was expected as `no_tool_call` instead of `json_fallback`. The registry accepts both new outcomes.

## [0.1.7] - 2026-12-23
### Fixed
- An invalid chat response from Ollama counts as one failed case instead of crashing the whole run.
- `caniollama check` shows a short error and exits with code 1 when Ollama's models can't be listed.
- Registry: `latest_suite_version` orders versions numerically, so `1.10.0` comes after `1.9.0`.
- Docs: the API guide and README examples match the registry's real responses.

## [0.1.6] - 2026-12-23
### Added
- `caniollama --version`.
### Fixed
- A model that isn't pulled now gives a clear error and exit code 1. It was reported as "rejected by backend" and could be submitted to the registry.
- Only Ollama's "does not support tools" error counts as "rejected by backend"; other request errors are reported as "error / timeout".
- `caniollama check <model>` shows and submits the model's quantization instead of "unknown".

## [0.1.5] - 2026-12-23
### Changed
- Registry: `X-Forwarded-For` is ignored unless `COMPAT_REGISTRY_TRUST_FORWARDED_FOR=true`. Self-hosters behind a reverse proxy should set it (already set for Vercel and `deploy/docker-compose.yml`).
- Registry container image now uses Python 3.13.
### Fixed
- Registry: submission timestamps without a timezone are treated as UTC.
- Registry: `case_results` is limited to 50 cases with IDs of up to 100 characters.

## [0.1.4] - 2026-11-07
### Changed
- Default registry URL is now `https://registry.caniollama.ghimireanjal.com.np` (the old `registry.caniollama.dev` never resolved, so `--submit` always failed).
### Fixed
- `caniollama --version` and the registry's `/health` reported `0.1.0`; the version now comes from package metadata.
### Added
- Postgres storage backend, used automatically when `DATABASE_URL` is set.
- Vercel deployment (`compat-registry/api/index.py`, `vercel.json`) for the public registry, backed by Neon Postgres.
- `compat-registry/deploy/`: Docker Compose + Caddy (automatic HTTPS) for self-hosting.
- Root CI (lint, type check, tests with coverage), CodeQL, Dependabot, docs site.
- Build provenance attestations for PyPI and container releases.

## [0.1.3] - 2026-08-09
### Fixed
- Clean release; Dockerfile no longer depends on `uv.lock`.

## [0.1.0] - 2026-08-09
### Added
- Initial CLI: `caniollama check [model]`
- Fixed test suite v1.0.0: single tool, 5-tool selection, no-tool control, multi-turn tool result
- Opt-in, metadata-only submission to the registry

[Unreleased]: https://github.com/AnjalLLL/caniollama/compare/v0.1.11...HEAD
[0.1.11]: https://github.com/AnjalLLL/caniollama/compare/v0.1.10...v0.1.11
[0.1.10]: https://github.com/AnjalLLL/caniollama/compare/v0.1.9...v0.1.10
[0.1.9]: https://github.com/AnjalLLL/caniollama/compare/v0.1.8...v0.1.9
[0.1.8]: https://github.com/AnjalLLL/caniollama/compare/v0.1.7...v0.1.8
[0.1.7]: https://github.com/AnjalLLL/caniollama/compare/v0.1.6...v0.1.7
[0.1.6]: https://github.com/AnjalLLL/caniollama/compare/v0.1.5...v0.1.6
[0.1.5]: https://github.com/AnjalLLL/caniollama/compare/v0.1.4...v0.1.5
[0.1.4]: https://github.com/AnjalLLL/caniollama/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/AnjalLLL/caniollama/compare/v0.1.0...v0.1.3
[0.1.0]: https://github.com/AnjalLLL/caniollama/releases/tag/v0.1.0
