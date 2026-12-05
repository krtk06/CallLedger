"""Cumulative regression suite."""
import json
import os
from pathlib import Path


def save_evidence(name: str, data) -> None:
    if directory := os.environ.get("YUBI_REGRESSION_EVIDENCE"):
        output = Path(directory)
        output.mkdir(parents=True, exist_ok=True)
        (output / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
