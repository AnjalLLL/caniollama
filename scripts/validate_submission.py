"""Validate PR result files using the registry's schema and directory layout."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft7Validator

DATA_DIR = Path(__file__).resolve().parents[1] / "compat-registry" / "data"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--results-dir", type=Path, default=DATA_DIR / "results")
    args = parser.parse_args()
    validator = Draft7Validator(
        json.loads((DATA_DIR / "schema.json").read_text()),
        format_checker=Draft7Validator.FORMAT_CHECKER,
    )
    failed = False
    for file in args.files:
        try:
            data = json.loads(file.read_text())
        except (OSError, ValueError) as exc:
            print(f"::error file={file}::Cannot read JSON: {exc}")
            failed = True
            continue
        errors = [e.message for e in validator.iter_errors(data)]
        if not errors:
            # Match FileStorageBackend's non-recursive model-directory lookup.
            model = data["model_name"].replace("/", "_").replace(":", "_")
            if file.absolute().parent != args.results_dir.absolute() / model:
                errors.append(f"Expected the report directly under results/{model}/")
        for error in errors:
            print(f"::error file={file}::{error}")
        failed |= bool(errors)
        if not errors:
            print(f"OK: {file}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
