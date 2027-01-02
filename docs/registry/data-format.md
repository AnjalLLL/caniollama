# Submission data format

This is the source of truth both `caniollama` (the CLI) and `compat-registry` (this
service) independently implement. It's kept as a doc, not a shared package, so the two
repos' release cycles stay fully decoupled.

```json
{
  "model_name": "qwen2.5-coder:7b",
  "model_quantization": "q4_K_M",
  "ollama_version": "0.6.2",
  "suite_version": "1.2.0",
  "os": "linux",
  "case_results": {
    "single_tool_basic": "structured_pass",
    "multi_tool_5x": "structured_pass",
    "multiturn_tool_result": "json_fallback",
    "no_tools_needed_control": "structured_pass"
  },
  "timestamp": "2026-08-02T10:15:00Z"
}
```

## Field reference

| Field | Type | Notes |
|---|---|---|
| `model_name` | string | As reported by `ollama list`, e.g. `qwen2.5-coder:7b` |
| `model_quantization` | string \| null | e.g. `q4_K_M`; null if Ollama doesn't report one |
| `ollama_version` | string | From `GET /api/version` on the local Ollama instance |
| `suite_version` | string | The `caniollama` test-suite version that produced this result |
| `os` | string | One of `linux`, `macos`, `windows`, `other` (`other` for systems the CLI does not recognise) |
| `case_results` | object | `case_id -> outcome`, see below; 1 to 50 cases, IDs up to 100 characters |
| `timestamp` | ISO 8601 datetime | UTC; assumed to be UTC if no offset is given |

`POST /submissions` returns HTTP 422 if there are no case results or if the
timestamp is more than 24 hours ahead of the registry clock. These checks
apply only to new submissions. The registry can still read older records.

## Outcome values

- `structured_pass` -- the expected tool called in the native `tool_calls` field, or a text answer where no call is
  expected (`no_tools_needed_control`, and `multiturn_tool_result` after the tool result)
- `json_fallback` -- tool-call intent present but only as JSON-shaped text in `content`
- `wrong_tool` -- native `tool_calls` field returned, but without the expected tool, or a repeated
  call in `multiturn_tool_result` after the tool result
- `no_tool_call` -- a plain-text answer where a tool call was expected
- `rejected` -- Ollama returned a 4xx because `tools` was included in the request
- `error` -- timeout, an empty response, or an unclassifiable failure

## What is never in this payload

No prompts, no model output text, no free-form fields. See `caniollama`'s
[privacy](../privacy.md) for the full explanation shown to users before they submit.
