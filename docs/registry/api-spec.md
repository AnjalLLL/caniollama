# API spec (prose)

FastAPI auto-generates the full OpenAPI schema at `/openapi.json` and an interactive UI
at `/docs`. This is a short prose summary for quick reference.

## `POST /submissions`
Create a new compatibility result. Open, no auth, rate-limited per IP
(`COMPAT_REGISTRY_RATE_LIMIT_PER_MINUTE`, default 10/min).
Body: see [data format](data-format.md). Returns `201` with the stored record (including its
generated `id`), or `422` on schema validation failure, or `429` if rate-limited.
A `429` response includes a `Retry-After` header giving the number of seconds to wait
before retrying (rounded up to at least one second).

## `GET /models`
Returns every model that has at least one submission, with quantizations seen, total
report count, and `latest_suite_version`. This is the same version selected by default
for `GET /models/{model_name}`: the newest reported version at or below the registry's
`current_suite_version`, or the newest reported version if all are newer. Quantizations
and the total report count still cover all versions.

## `GET /models/{model_name}`
Returns a full compatibility summary for one model: report counts broken down by
quantization and by Ollama version, plus per-test-case pass rates. `404` if the model
has no reports yet. `model_name` may contain a `:` tag (e.g. `qwen2.5-coder:7b`) and is
matched via a path-type parameter to support that.

Each entry in `pass_rate_by_case` includes an `outcomes` object that counts the results
reported for that case. Only observed outcomes appear. Their counts sum to the case's
`total_reports`, and only `structured_pass` counts toward `pass_rate`.

Results from different test suite versions are never combined. By default the summary
covers the newest suite version the model has reports for that isn't newer than the
registry's `current_suite_version`. `POST /submissions` accepts any version, so this keeps
a report marked `999.0.0` from hiding the real ones. If a model only has reports under
newer versions, the newest of those is used.

Add `?suite_version=1.0.0` to read another one, or get a `404` if the model has no reports
under it. `suite_version` in the response says which one was used, and every count and rate
covers only that version.
`total_reports` in `GET /models` still counts all versions.

## `GET /stats`
Registry-wide totals: submission count, model count, most-tested models, and the
current expected suite version.

## `GET /health`
Liveness check, always `200 {"status": "ok"}` if the service is up.

## `GET /version`
Service version and current expected suite version -- lets an out-of-date `caniollama`
CLI install detect it should upgrade.
