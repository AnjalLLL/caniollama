# caniollama

Does this local Ollama model actually support tool calling? Find out in seconds, not by
reading a six-month-old blog post.

```bash
uvx caniollama check qwen2.5-coder:7b
```

Check several models in one command:

```bash
uvx caniollama check llama3 qwen2.5:7b
```

Models run one at a time in the order given. Repeated names, including `llama3`
and `llama3:latest`, run once. If a model is missing, the remaining checks still
run and the command exits with status 1.

Or test everything you've pulled:

```bash
uvx caniollama check
```

## What it does

Runs a small, fixed test suite against a locally running Ollama instance and classifies
each case by what the model and backend returned:

1. **Structured pass** -- the model returns a proper `tool_calls` field.
2. **JSON-in-content fallback** -- the model knows tool calling exists but emits the
   intent as JSON-shaped text instead of the structured field.
3. **Rejected by backend** -- Ollama rejects the request with tools.
4. **Wrong tool** (`wrong_tool`) -- the model called only other tools or repeated a call after its result.
5. **No tool call** (`no_tool_call`) -- the model returned plain text where a tool call was expected.
6. **Error or timeout** -- the request failed or exceeded its time limit. The Detail column includes the configured limit for timeouts; use `--timeout` to adjust it.

After a run, you'll be asked -- every time, explicitly -- whether to submit the result
(metadata only: model name, quantization, Ollama version, pass/fail per case) to the
public [caniollama registry](https://github.com/AnjalLLL/caniollama/tree/main/compat-registry). See
[`docs/privacy.md`](https://anjallll.github.io/caniollama/privacy/) for exactly what is and isn't ever sent.

## Install

No install needed for a one-off check:

```bash
uvx caniollama check <model>
# or
pipx run caniollama check <model>
```

For repeated use:

```bash
uv tool install caniollama
```

## Development

```bash
uv sync
uv run pytest
uv run ruff check .
uv run mypy src
```

## License

MIT
