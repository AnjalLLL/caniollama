"""Vercel entry point (see [tool.vercel] in pyproject.toml)."""

import os
import sys
from pathlib import Path

# Vercel may not install this project as a package; make src/ importable either way.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

# Vercel overwrites X-Forwarded-For with the real client IP, so it is safe to trust here.
os.environ.setdefault("COMPAT_REGISTRY_TRUST_FORWARDED_FOR", "true")

from compat_registry.main import app

__all__ = ["app"]
