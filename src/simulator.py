"""Source-side simulator: consume scripted inputs, suppress paused speech, and deliver observations."""

from dataclasses import replace
from hashlib import sha256
import json
import sqlite3

from .call_control import dispatch, handoff_record, respond_to_input
from .contracts import Call, Receipt
from .ingestion import accept
from .journaling import register, write_transaction


def deliver(db: sqlite3.Connection, call: Call, event: Receipt) -> bool:
    if event.call_id != call.call_id:
        raise ValueError("Simulator input belongs to another call")
    # Resume effects committed by an interrupted delivery before admitting another input.
    dispatch(db, call.call_id)
    body = json.dumps(event.wire(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fingerprint = sha256(body.encode("utf-8")).hexdigest()
    with write_transaction(db):
        register(db, call)
        previous = db.execute("SELECT fingerprint,emitted FROM simulator_inputs WHERE event_id=?",
                              (event.event_id,)).fetchone()
        if previous:
            if fingerprint != previous[0]:
                raise ValueError("Conflicting simulator input replay")
            emitted = bool(previous[1])
        else:
            # Another writer may have committed a command since our first dispatch.
            # Finish it under the same write lock that admits this input.
            dispatch(db, call.call_id)
            tail = db.execute("""SELECT position,received_ms FROM simulator_inputs WHERE call_id=?
                                 ORDER BY position DESC LIMIT 1""", (call.call_id,)).fetchone() or (0, 0)
            if not tail[0] and db.execute("SELECT 1 FROM receipts WHERE call_id=? LIMIT 1", (call.call_id,)).fetchone():
                raise ValueError("Existing auditor-only history requires a separate simulator call ID")
            if event.sequence != tail[0] + 1 or event.received_ms < tail[1]:
                raise ValueError("Simulator inputs must follow source delivery order")
            state = handoff_record(db, call.call_id)
            emitted = True
            if state and state["agent_paused"]:
                if event.kind == "turn" and event.payload.speaker == "agent":
                    emitted = False
                if event.kind == "completed" and not (state["operator_connected"] or state["callbacks"]):
                    emitted = False
            if event.kind == "observation":
                emitted = respond_to_input(db, event, state)
            elif emitted:
                last, spoken = db.execute("""SELECT COALESCE(MAX(sequence),0),COALESCE(MAX(turn_sequence),0)
                                             FROM receipts WHERE call_id=?""", (call.call_id,)).fetchone()
                payload = replace(event.payload, sequence=spoken+1) if event.kind == "turn" else event.payload
                accept(db, call, replace(event, sequence=last+1, payload=payload))
            db.execute("INSERT INTO simulator_inputs VALUES (?,?,?,?,?,?)",
                       (event.event_id, call.call_id, event.sequence, event.received_ms, fingerprint, emitted))
    # The decision and its intents are durable before the receiver observes them.
    dispatch(db, call.call_id)
    return emitted
