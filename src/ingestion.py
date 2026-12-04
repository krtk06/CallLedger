"""Commit each received event before the simulator delivers the next."""

import sqlite3

from .simulation import Event


def receive(db: sqlite3.Connection, call_id: str, sequence: int, event: Event) -> None:
    if not call_id.strip() or sequence < 1 or event.at_ms < 0:
        raise ValueError("A call ID, positive sequence and nonnegative time are required")
    if event.kind == "turn":
        if event.speaker not in {"agent", "borrower"} or not event.text.strip():
            raise ValueError("A turn requires a known speaker and original text")
    elif event.kind != "completed" or event.speaker or event.text:
        raise ValueError("Expected a turn or a completion without speech")

    values = (event.kind, event.at_ms, event.speaker, event.text)
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("""
            SELECT kind, at_ms, speaker, text FROM events WHERE call_id = ? AND sequence = ?
        """, (call_id, sequence)).fetchone()
        if existing is not None:
            if existing != values:
                raise ValueError("Conflicting replay for an existing event")
            return
        previous = db.execute("""
            SELECT sequence, kind, at_ms FROM events WHERE call_id = ?
            ORDER BY sequence DESC LIMIT 1
        """, (call_id,)).fetchone()
        last_sequence, last_kind, last_ms = previous or (0, "", 0)
        if sequence != last_sequence + 1 or last_kind == "completed" or event.at_ms < last_ms:
            raise ValueError("Event is out of order or the call has completed")
        if event.kind == "completed" and previous is None:
            raise ValueError("A sample call needs at least one turn")
        db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)", (call_id, sequence, *values))
