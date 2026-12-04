"""Commit one immutable receipt and its call metadata atomically."""

import sqlite3

from .contracts import Call, Receipt
from .journaling import append, legacy_call, legacy_receipt, register, write_transaction
from .simulation import Event
from .live import RULE_VERSION, audit_receipt
from .final_queue import queue_receipt


def accept(db: sqlite3.Connection, call: Call, event: Receipt) -> None:
    if call.call_id != event.call_id:
        raise ValueError("Receipt belongs to a different call")
    with write_transaction(db):
        register(db, call)
        inserted = append(db, event)
        backdates = db.execute("""SELECT 1 FROM decisions WHERE call_id=? AND through_sequence<?
                                  AND decision_ms>? LIMIT 1""", (call.call_id, event.sequence,
                                                                 event.received_ms)).fetchone()
        if backdates:
            raise ValueError("Receipt would change the evidence available at a recorded decision time")
        if inserted and call.audit_version == RULE_VERSION:
            audit_receipt(db, event)
        if inserted:
            queue_receipt(db, call.call_id, event.kind)


def receive(db: sqlite3.Connection, call_id: str, sequence: int, event: Event) -> None:
    receipt = legacy_receipt(call_id, sequence, event.kind, event.at_ms, event.speaker, event.text)
    accept(db, legacy_call(call_id), receipt)
