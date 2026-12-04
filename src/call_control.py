"""Local command receiver. The journal distinguishes an intent, its effect and its acknowledgment."""

import json
import sqlite3

from .audit_trail import request_command
from .contracts import Observation, Receipt
from .final_queue import queue_receipt
from .journaling import append, write_transaction


def handoff_record(db: sqlite3.Connection, call_id: str) -> dict | None:
    trigger = db.execute("""SELECT c.command_id,c.decision_id,l.cause_event FROM commands c
                            JOIN live_findings l ON l.decision_id=c.decision_id
                            WHERE c.call_id=? AND c.kind='transfer'""", (call_id,)).fetchone()
    if not trigger:
        return None
    transfer, decision, cause = trigger
    rows = db.execute("""SELECT r.event_id,r.sequence,r.occurred_ms,r.body,h.command_id
                         FROM receipts r JOIN handoff_events h USING(event_id)
                         WHERE r.call_id=? ORDER BY r.sequence""", (call_id,))
    trace = []
    for event_id, sequence, at_ms, body, command in rows:
        trace.append({"event_id": event_id, "sequence": sequence, "at_ms": at_ms,
                      "command_id": command, **json.loads(body)["payload"]})
    actions = [e["action"] for e in trace]
    requests = [
        {"command_id": identity, "kind": kind, "decision_id": decision_id, "issued_ms": at,
         "acceptance_id": acceptance, "acknowledged": bool(ack)}
        for identity, kind, decision_id, at, acceptance, ack in db.execute(
            """SELECT c.command_id,c.kind,c.decision_id,COALESCE(r.received_ms,d.decision_ms),
                      c.acceptance_id,s.acknowledged
               FROM commands c JOIN decisions d USING(decision_id)
               LEFT JOIN receipts r ON r.event_id=c.acceptance_id
               LEFT JOIN simulator_effects s USING(command_id) WHERE c.call_id=? ORDER BY c.rowid""", (call_id,))
    ]
    completed = db.execute("SELECT 1 FROM receipts WHERE call_id=? AND kind='completed'", (call_id,)).fetchone()
    return {"transfer_id": transfer, "decision_id": decision, "cause_event": cause, "trace": trace, "requests": requests,
            "stage": actions[-1] if actions else "pause_requested",
            "agent_paused": "agent_paused" in actions, "borrower_connected": not bool(completed),
            "queued": not completed and "queue_entered" in actions and
                      not any(a in actions for a in ("operator_connected", "callback_accepted")),
            "operator_connected": "operator_connected" in actions,
            "transfer_attempts": actions.count("transfer_started"), "callbacks": actions.count("callback_requested")}


def observe(db, call_id, command_id, event_id, action, request_id, at_ms, *, occurred_ms=None):
    """Append an observed event in the caller's transaction and link it to the requested action."""
    last, = db.execute("SELECT COALESCE(MAX(sequence),0) FROM receipts WHERE call_id=?", (call_id,)).fetchone()
    event = Receipt(event_id, call_id, last + 1, "observation", at_ms if occurred_ms is None else occurred_ms,
                    at_ms, Observation(action, request_id))
    append(db, event)
    db.execute("INSERT INTO handoff_events VALUES (?,?)", (event_id, command_id))
    queue_receipt(db, call_id, "observation")


def apply_command(db: sqlite3.Connection, command_id: str) -> None:
    with write_transaction(db):
        if db.execute("SELECT 1 FROM simulator_effects WHERE command_id=?", (command_id,)).fetchone():
            return
        row = db.execute("""SELECT c.call_id,c.kind,c.request_id,COALESCE(r.received_ms,d.decision_ms)
                            FROM commands c JOIN decisions d USING(decision_id)
                            JOIN live_findings l USING(decision_id)
                            JOIN simulator_inputs i ON i.event_id=l.cause_event
                            LEFT JOIN receipts r ON r.event_id=c.acceptance_id WHERE c.command_id=?""",
                         (command_id,)).fetchone()
        if not row:
            raise ValueError("Command has no simulator-delivered cause")
        call_id, kind, request, at_ms = row
        if kind == "transfer":
            state = handoff_record(db, call_id)
            if not state or not state["agent_paused"]:
                raise ValueError("Transfer requires an observed agent pause")
        action = {"pause": "agent_paused", "transfer": "transfer_started", "callback": "callback_requested"}[kind]
        observe(db, call_id, command_id, command_id + "/observed", action, request or command_id, at_ms)
        db.execute("INSERT INTO simulator_effects(command_id) VALUES (?)", (command_id,))


def acknowledge(db: sqlite3.Connection, command_id: str) -> None:
    with write_transaction(db):
        result = db.execute("UPDATE simulator_effects SET acknowledged=1 WHERE command_id=?", (command_id,))
        if result.rowcount != 1:
            raise ValueError("Cannot acknowledge a command before applying it")


def dispatch(db: sqlite3.Connection, call_id: str) -> None:
    pending = db.execute("""SELECT c.command_id FROM commands c JOIN live_findings l USING(decision_id)
                            JOIN simulator_inputs i ON i.event_id=l.cause_event
                            LEFT JOIN simulator_effects s USING(command_id)
                            WHERE c.call_id=? AND COALESCE(s.acknowledged,0)=0 ORDER BY c.rowid""",
                         (call_id,)).fetchall()
    for command_id, in pending:
        apply_command(db, command_id)
        acknowledge(db, command_id)


# Which simulator inputs are valid after the most recent observed effect.
TRANSITIONS = {
    "transfer_started": {"queue_entered", "transfer_rejected"},
    "queue_entered": {"operator_connected", "operator_unavailable"},
    "callback_or_wait_offered": {"operator_connected", "callback_accepted", "keep_waiting"},
    "keep_waiting": {"operator_connected"},
    "callback_offered": {"callback_accepted", "callback_declined", "no_response"},
    "no_response": {"callback_accepted", "callback_declined"},
}
CONTROL_INPUTS = frozenset().union(*TRANSITIONS.values())


def respond_to_input(db, event: Receipt, state: dict | None) -> bool:
    """Apply one new operator/borrower input; delivery retries are filtered by the simulator."""
    payload = event.payload
    if not isinstance(payload, Observation):
        raise ValueError("Expected a simulator observation")
    action = payload.action
    if action not in CONTROL_INPUTS:
        raise ValueError(f"Unknown operator or borrower input {action}")
    if state and any(e["action"] == action and e["request_id"] == payload.request_id for e in state["trace"]):
        return False
    if not state or not state["borrower_connected"] or action not in TRANSITIONS.get(state["stage"], ()):
        raise ValueError(f"Unexpected handoff input {action}")
    transfer = state["transfer_id"]
    response = action in {"callback_accepted", "keep_waiting", "callback_declined", "no_response"}
    expected_request = state["trace"][-1]["request_id"] if response else transfer
    if payload.request_id != expected_request:
        raise ValueError("Input belongs to a different transfer or callback offer")
    prerequisite = state["trace"][-1]
    if response:
        prerequisite = next(e for e in state["trace"] if e["event_id"] == expected_request)
    if event.occurred_ms < prerequisite["at_ms"]:
        raise ValueError("Handoff input predates the action it responds to")
    observe(db, event.call_id, transfer, event.event_id, action, payload.request_id, event.received_ms,
            occurred_ms=event.occurred_ms)
    if action in {"operator_unavailable", "transfer_rejected"}:
        offer = "callback_or_wait_offered" if action == "operator_unavailable" else "callback_offered"
        offer_id = event.event_id + "/offer"
        observe(db, event.call_id, transfer, offer_id, offer, offer_id, event.received_ms)
    elif action == "callback_accepted":
        request_command(db, payload.request_id + "/callback", state["decision_id"], "callback", event.event_id)
    return True
