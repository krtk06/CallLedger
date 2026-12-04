"""Append-only audit decisions, command intents, and case membership."""

import json
import sqlite3
from dataclasses import asdict, dataclass

from .contracts import nonnegative, require_text
from .journaling import timeline


@dataclass(frozen=True)
class Decision:
    decision_id: str
    call_id: str
    policy: str
    outcome: str
    reason: str
    turn_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    decision_ms: int
    through_sequence: int
    previous_id: str | None = None


def save_decision(db: sqlite3.Connection, d: Decision) -> None:
    require_text(d.decision_id, d.call_id, d.reason, *d.turn_ids, *d.evidence_ids)
    nonnegative(d.decision_ms, d.through_sequence)
    if d.policy not in {"disclosure", "accuracy", "credentials"} or d.outcome not in {
        "flagged", "inconclusive", "permitted", "violation"
    }:
        raise ValueError("Unknown policy or decision outcome")
    with db:
        db.execute("BEGIN IMMEDIATE")
        known = timeline(db, d.call_id, d.through_sequence)
        if not known or known[-1].sequence != d.through_sequence or known[-1].received_ms > d.decision_ms:
            raise ValueError("Invalid decision receipt cutoff")
        following = db.execute("SELECT received_ms FROM receipts WHERE call_id=? AND sequence=?",
                               (d.call_id, d.through_sequence + 1)).fetchone()
        if following and following[0] < d.decision_ms:
            raise ValueError("Cutoff excludes evidence already received at decision time")
        turns = {e.payload.turn_id for e in known if e.kind == "turn"}
        if not d.turn_ids or not set(d.turn_ids) <= turns or not set(d.evidence_ids) <= {e.event_id for e in known}:
            raise ValueError("Decision cites an unavailable turn or receipt")
        root = d.decision_id
        if d.previous_id is not None:
            previous = db.execute("""SELECT call_id,policy,decision_ms,through_sequence,finding_id
                                     FROM decisions WHERE decision_id=?""", (d.previous_id,)).fetchone()
            if (previous is None or previous[:2] != (d.call_id, d.policy)
                    or previous[2] > d.decision_ms or previous[3] > d.through_sequence):
                raise ValueError("Invalid revision predecessor")
            root = previous[4]
        values = (d.decision_id, d.call_id, d.policy, d.outcome, d.reason, json.dumps(d.turn_ids),
                  json.dumps(d.evidence_ids), d.decision_ms, d.through_sequence, d.previous_id, root)
        db.execute("""INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)
                      ON CONFLICT(decision_id) DO NOTHING""", values)
        if db.execute("SELECT * FROM decisions WHERE decision_id=?", (d.decision_id,)).fetchone() != values:
            raise ValueError("Conflicting decision replay")


def decision_snapshot(db: sqlite3.Connection, decision_id: str) -> dict:
    row = db.execute("""SELECT decision_id,call_id,policy,outcome,reason,turn_ids,evidence_ids,
                               decision_ms,through_sequence,previous_id
                        FROM decisions WHERE decision_id=?""", (decision_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown decision ID")
    decision = Decision(*row[:5], tuple(json.loads(row[5])), tuple(json.loads(row[6])), *row[7:])
    receipts = timeline(db, decision.call_id, decision.through_sequence)
    return {"decision": asdict(decision), "known_events": [event.wire() for event in receipts]}


def request_command(db: sqlite3.Connection, command_id: str, decision_id: str, kind: str,
                    acceptance_id: str | None = None) -> None:
    require_text(command_id, decision_id)
    if kind not in {"pause", "transfer", "callback"} or (kind == "callback") != (acceptance_id is not None):
        raise ValueError("Only callbacks require a borrower acceptance")
    with db:
        db.execute("BEGIN IMMEDIATE")
        decision = db.execute("SELECT call_id,policy,outcome FROM decisions WHERE decision_id=?",
                              (decision_id,)).fetchone()
        if not decision or decision[1:] != ("credentials", "violation"):
            raise ValueError("Command requires an established credential violation")
        call_id = decision[0]
        request_id = None
        if acceptance_id is not None:
            row = db.execute("""SELECT body FROM receipts WHERE call_id=? AND event_id=?
                                AND kind='observation'""", (call_id, acceptance_id)).fetchone()
            if not row or json.loads(row[0])["payload"]["action"] != "callback_accepted":
                raise ValueError("Missing observed borrower acceptance")
            request_id = json.loads(row[0])["payload"]["request_id"]
        values = (command_id, call_id, decision_id, kind, acceptance_id, request_id)
        db.execute("INSERT INTO commands VALUES (?,?,?,?,?,?) ON CONFLICT(command_id) DO NOTHING", values)
        if db.execute("SELECT * FROM commands WHERE command_id=?", (command_id,)).fetchone() != values:
            raise ValueError("Conflicting command replay")


def refer(db: sqlite3.Connection, decision_id: str) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT call_id,finding_id,outcome FROM decisions WHERE decision_id=?",
                         (decision_id,)).fetchone()
        if not row or row[2] != "inconclusive":
            raise ValueError("Referral requires an inconclusive decision")
        db.execute("INSERT INTO review_cases VALUES (?) ON CONFLICT DO NOTHING", (row[0],))
        db.execute("INSERT INTO case_findings VALUES (?,?) ON CONFLICT DO NOTHING", row[:2])
