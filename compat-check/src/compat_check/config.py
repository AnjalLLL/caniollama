"""Runtime configuration, resolved from environment variables with sane defaults."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass


def _timeout(name: str, default: str) -> float:
    message = f"{name} must be a positive finite number"
    try:
        value = float(os.environ.get(name, default))
    except ValueError:
        raise SystemExit(message) from None
    if not math.isfinite(value) or value <= 0:
        raise SystemExit(message)
    return value


@dataclass(frozen=True)
class Settings:
    ollama_base_url: str = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
    registry_base_url: str = os.environ.get(
        "CANIOLLAMA_REGISTRY_URL", "https://registry.caniollama.ghimireanjal.com.np"
    )
    request_timeout_seconds: float = _timeout("CANIOLLAMA_TIMEOUT", "30")
    submit_timeout_seconds: float = _timeout("CANIOLLAMA_SUBMIT_TIMEOUT", "10")
    # Only for an optional upgrade hint, so a slow registry must not hold up the run.
    version_check_timeout_seconds: float = 2.0
    model_load_timeout_seconds: float = 120.0


settings = Settings()
