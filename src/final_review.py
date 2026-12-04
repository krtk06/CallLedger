"""Publish a transcript report only after durable call completion."""

import sqlite3
from dataclasses import dataclass

from .simulation import Event
from .call_control import handoff_record
from .storage import history


@dataclass(frozen=True)
class Report:
    call_id: str
    duration_ms: int
    turns: tuple[Event, ...]
    handoff: dict | None = None


def report_for(db: sqlite3.Connection, call_id: str) -> Report | None:
    events = history(db, call_id)
    if not events or events[-1].kind != "completed":
        return None
    return Report(call_id, events[-1].at_ms, events[:-1], handoff_record(db, call_id))
