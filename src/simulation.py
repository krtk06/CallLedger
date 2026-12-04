"""Repeatable transcript delivery with synthetic time offsets."""

import json
from dataclasses import dataclass
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "fixtures" / "reminder-en-v1.json"


@dataclass(frozen=True)
class Event:
    kind: str
    at_ms: int
    speaker: str = ""
    text: str = ""


def sample(seed: int | None = None) -> tuple[str, tuple[Event, ...]]:
    fixture = json.loads(MANIFEST.read_text(encoding="utf-8"))
    seed = fixture["default_seed"] if seed is None else seed
    call_id = f"{fixture['fixture_id']}-{seed}"
    return call_id, tuple(Event(**item) for item in fixture["events"])
