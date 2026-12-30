# API Integration Guide

This guide is for tool builders who want to integrate with the caniollama registry API to query model compatibility data.

## Overview

The caniollama registry provides a read-only HTTP API for querying tool-calling compatibility results across models. This is useful for:

- Model selection tools (like localgate) that want to show compatibility badges
- CLI tools that recommend models based on tool-calling support
- Dashboards and monitoring systems
- Research and analysis tools

## Base URL

Production registry: `https://registry.caniollama.ghimireanjal.com.np`

For local development: `http://localhost:8000`

## Authentication

None required for read-only endpoints. All GET endpoints are public.

## Endpoints

### GET /models

Returns a JSON array of models with submitted compatibility data.

```json
[
  {
    "model_name": "qwen2.5-coder:7b",
    "quantizations": ["q4_K_M"],
    "total_reports": 15,
    "latest_suite_version": "1.0.0"
  }
]
```

- `model_name`: Model identifier as it appears in Ollama.
- `quantizations`: Known quantizations reported for the model.
- `total_reports`: Number of submitted reports for the model.
- `latest_suite_version`: Latest reported test-suite version for the model.

### GET /models/{model_name}

Returns a compatibility summary, or `404 Not Found` if the model has no reports.

```json
{
  "model_name": "qwen2.5-coder:7b",
  "suite_version": "1.0.0",
  "total_reports": 15,
  "first_seen": "2026-08-01T10:00:00Z",
  "last_seen": "2026-08-04T10:00:00Z",
  "per_quantization": {"q4_K_M": 15},
  "per_ollama_version": {"0.6.2": 10, "0.6.3": 5},
  "pass_rate_by_case": [
    {
      "case_id": "multi_tool_5x",
      "pass_rate": 0.8,
      "total_reports": 15,
      "outcomes": {"structured_pass": 12, "json_fallback": 3}
    },
    {
      "case_id": "single_tool_basic",
      "pass_rate": 0.9333,
      "total_reports": 15,
      "outcomes": {"structured_pass": 14, "rejected": 1}
    }
  ]
}
```

- `model_name`: Model identifier.
- `suite_version`: Test-suite version the summary covers. It is the newest one with reports for the model that isn't newer than the registry's `current_suite_version`, unless the request selects another with `?suite_version=`.
- `total_reports`: Number of reports included in the summary.
- `first_seen` and `last_seen`: Earliest and latest submission timestamps. The schema allows null.
- `per_quantization` and `per_ollama_version`: Report counts by quantization and Ollama version. Reports without a quantization are counted as `unknown`.
- `pass_rate_by_case`: One entry per reported case. Each has a `case_id`, the fraction of reports for that case with a `structured_pass` outcome in `pass_rate`, and the number of reports for that case in `total_reports`.

The `outcomes` object counts each [outcome type](#outcome-types) reported for that case in the selected suite version. Missing keys mean zero. In the example, 12 of 15 reports passed `multi_tool_5x`. The other three returned tool calls as JSON in the text response.

Treat a 404 as unknown compatibility.

### GET /stats

Returns registry-wide counts, the most tested model names, and the current suite version.

```json
{
  "total_submissions": 156,
  "total_models": 23,
  "most_tested_models": ["qwen2.5-coder:7b"],
  "current_suite_version": "1.2.0"
}
```

### GET /health

Returns `{"status": "ok"}`. Use `GET /version` for the service and suite versions.

## Integration Examples

### Python with httpx

```python
import httpx

REGISTRY_URL = "https://registry.caniollama.ghimireanjal.com.np"

def get_model_compatibility(model_name: str) -> dict | None:
    """Fetch compatibility data for a model, return None if no data exists."""
    response = httpx.get(f"{REGISTRY_URL}/models/{model_name}")
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response.json()

# Usage
result = get_model_compatibility("qwen2.5-coder:7b")
if result:
    for case in result["pass_rate_by_case"]:
        print(f"{case['case_id']}: {case['pass_rate']:.0%}")
else:
    print("No compatibility data available")
```

### JavaScript/TypeScript with fetch

```typescript
const REGISTRY_URL = "https://registry.caniollama.ghimireanjal.com.np";

interface ModelSummary {
  model_name: string;
  total_reports: number;
  first_seen: string | null;
  last_seen: string | null;
  per_quantization: Record<string, number>;
  per_ollama_version: Record<string, number>;
  pass_rate_by_case: {
    case_id: string;
    pass_rate: number;
    total_reports: number;
    outcomes: Record<string, number>;
  }[];
}

async function getModelCompatibility(
  modelName: string
): Promise<ModelSummary | null> {
  const response = await fetch(`${REGISTRY_URL}/models/${modelName}`);
  
  if (response.status === 404) {
    return null;
  }
  
  if (!response.ok) {
    throw new Error(`Registry error: ${response.statusText}`);
  }
  
  return response.json();
}
```

### curl

```bash
# List all models
curl https://registry.caniollama.ghimireanjal.com.np/models

# Get specific model details
curl https://registry.caniollama.ghimireanjal.com.np/models/qwen2.5-coder:7b

# Check if model has data (returns 404 if not)
curl -i https://registry.caniollama.ghimireanjal.com.np/models/unknown-model:latest
```

## Rate Limiting

Current rate limit: **10 requests per minute per IP** for `POST /submissions`. Read endpoints are not limited.

If you need higher limits for production use, please open an issue at https://github.com/AnjalLLL/caniollama/issues

## Interpreting Results

### Pass Rate Thresholds

Suggested interpretation:
- `>= 0.9`: Excellent tool-calling support
- `0.7 - 0.9`: Good support with occasional fallbacks
- `0.5 - 0.7`: Partial support, may require workarounds
- `< 0.5`: Poor tool-calling support

### Outcome Types

1. **`structured_pass`**: Model properly used the tool_calls field (best)
2. **`json_fallback`**: Model generated tool call JSON but in content field (acceptable fallback)
3. **`wrong_tool`**: Model called a tool that wasn't the right one, or repeated a call after its result
4. **`no_tool_call`**: Model answered in plain text where a call was expected
5. **`rejected`**: Backend rejected the tools parameter (incompatible)
6. **`error`**: Timeout or other error (needs investigation)

### Sample Size

Always check `total_reports` before making decisions. A model with 2 reports is less reliable than one with 50 reports.

## API Stability

**Current status:** Pre-1.0, but response schemas are stable

- Field names and types will not change in minor versions
- New fields may be added (safe to ignore)
- Endpoint paths will not change
- 404 behavior for unknown models is guaranteed

## Error Handling

All error responses follow this format:

```json
{
  "detail": "Human-readable error message"
}
```

Common status codes:
- `200`: Success
- `404`: Model not found (no data exists)
- `422`: Invalid request (malformed model name)
- `429`: Rate limit exceeded
- `500`: Server error

## Support

- Issues: https://github.com/AnjalLLL/caniollama/issues
- Documentation: https://github.com/AnjalLLL/caniollama
- Registry source: https://github.com/AnjalLLL/caniollama/tree/main/compat-registry
