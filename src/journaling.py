"""Durable versioned receipts, ordered by delivery within a call."""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import astuple

from .contracts import Call, Receipt, Turn


@contextmanager
def write_transaction(db: sqlite3.Connection):
    """Participate in live receipt ingestion or own a standalone write."""
    if db.in_transaction:
        yield
    else:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield


def legacy_call(call_id: str) -> Call:
    # Only the bundled Phase 0 fixture has known scenario and language metadata.
    sample = call_id.startswith("reminder-en-v1-")
    return Call(call_id, "reminder-en-v1" if sample else "unknown",
                "en" if sample else "unknown", "skeleton", "unevaluated")


def legacy_receipt(call_id, sequence, kind, at_ms, speaker, text) -> Receipt:
    if kind == "turn":
        payload = Turn(f"turn-{sequence}", sequence, speaker, text)
    elif kind == "completed" and not speaker and not text:
        payload = None
    else:
        raise ValueError("Invalid transcript event")
    return Receipt(f"{call_id}/{sequence}", call_id, sequence, kind, at_ms, at_ms, payload)


def register(db: sqlite3.Connection, call: Call) -> None:
    values = astuple(call)
    db.execute("INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(call_id) DO NOTHING", values)
    saved = db.execute("SELECT * FROM calls WHERE call_id=?", (call.call_id,)).fetchone()
    if saved != values:
        raise ValueError("Conflicting call metadata")


def append(db: sqlite3.Connection, event: Receipt) -> bool:
    """Caller owns the write transaction, including call registration if needed."""
    body = json.dumps(event.wire(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    previous = db.execute("SELECT body FROM receipts WHERE event_id=?", (event.event_id,)).fetchone()
    if previous:
        if previous[0] != body:
            raise ValueError("Conflicting replay for an existing event ID")
        return False
    tail = db.execute("""SELECT sequence, received_ms FROM receipts WHERE call_id=?
                         ORDER BY sequence DESC LIMIT 1""", (event.call_id,)).fetchone() or (0, 0)
    if event.sequence != tail[0] + 1 or event.received_ms < tail[1]:
        raise ValueError("Receipts must follow delivery order")
    turn = event.payload if isinstance(event.payload, Turn) else None
    if event.kind in {"turn", "completed"}:
        prior = db.execute("""SELECT kind, occurred_ms, turn_sequence FROM receipts
                              WHERE call_id=? AND kind IN ('turn','completed')
                              ORDER BY sequence DESC LIMIT 1""", (event.call_id,)).fetchone()
        if prior and (prior[0] == "completed" or prior[1] > event.occurred_ms):
            raise ValueError("Out-of-order speech or call already completed")
        if event.kind == "completed" and not prior:
            raise ValueError("A call must have a turn before completion")
        if turn and turn.sequence != (prior[2] + 1 if prior else 1):
            raise ValueError("Transcript sequences must be contiguous")
    db.execute("""INSERT INTO receipts(event_id,call_id,sequence,kind,occurred_ms,received_ms,
                                       turn_id,turn_sequence,body) VALUES (?,?,?,?,?,?,?,?,?)""",
               (event.event_id, event.call_id, event.sequence, event.kind, event.occurred_ms,
                event.received_ms, turn.turn_id if turn else None, turn.sequence if turn else None, body))
    return True


def timeline(db: sqlite3.Connection, call_id: str, through_sequence: int | None = None) -> tuple[Receipt, ...]:
    rows = db.execute("""SELECT body FROM receipts WHERE call_id=? AND sequence<=?
                         ORDER BY sequence""", (call_id, 2**63-1 if through_sequence is None else through_sequence))
    return tuple(Receipt.from_wire(json.loads(body)) for body, in rows)
