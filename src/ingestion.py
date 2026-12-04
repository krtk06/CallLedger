"""Commit one immutable receipt and its call metadata atomically."""

import sqlite3

from .contracts import Call, Receipt
from .journaling import append, legacy_call, legacy_receipt, register
from .simulation import Event


def accept(db: sqlite3.Connection, call: Call, event: Receipt) -> None:
    if call.call_id != event.call_id:
        raise ValueError("Receipt belongs to a different call")
    with db:
        db.execute("BEGIN IMMEDIATE")
        register(db, call)
        append(db, event)


def receive(db: sqlite3.Connection, call_id: str, sequence: int, event: Event) -> None:
    receipt = legacy_receipt(call_id, sequence, event.kind, event.at_ms, event.speaker, event.text)
    accept(db, legacy_call(call_id), receipt)
