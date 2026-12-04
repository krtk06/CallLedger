"""Evaluate and publish within the same transaction as the decisive receipt."""

import json
import sqlite3

from .audit_trail import Decision, request_command, save_decision
from .call_control import handoff_record
from .contracts import Receipt
from .fixtures import installment_evidence
from .journaling import timeline
from .language import quotes
from .policy import Finding, accuracy, credential_findings, disclosure, disclosure_span

RULE_VERSION = "live-rules-v1"


def publish(db: sqlite3.Connection, event: Receipt, finding: Finding) -> None:
    cause = finding.turns[-1]
    root = f"{cause.event_id}/{finding.policy}"
    if finding.policy == "credentials" and len(finding.turns) > 1:
        possible_root = f"{finding.turns[0].event_id}/credentials"
        existing = db.execute("SELECT outcome FROM decisions WHERE finding_id=? ORDER BY rowid DESC LIMIT 1",
                              (possible_root,)).fetchone()
        if existing == ("flagged",):
            root = possible_root
    previous = db.execute("""SELECT decision_id,outcome,reason,turn_ids,evidence_ids FROM decisions
                             WHERE finding_id=? ORDER BY rowid DESC LIMIT 1""", (root,)).fetchone()
    turns = tuple(t.payload.turn_id for t in finding.turns)
    evidence = tuple(dict.fromkeys(e.event_id for e in (*finding.turns, *finding.evidence)))
    if previous and previous[1:] == (finding.outcome, finding.reason, json.dumps(turns), json.dumps(evidence)):
        return
    decision_id = root if previous is None else f"{root}/at-{event.sequence}"
    decision = Decision(decision_id, event.call_id, finding.policy, finding.outcome, finding.reason,
                        turns, evidence, event.received_ms, event.sequence, previous[0] if previous else None)
    save_decision(db, decision)
    db.execute("INSERT INTO live_findings VALUES (?,?,?)", (decision_id, cause.event_id, json.dumps(finding.spans)))
    if finding.policy == "credentials" and finding.outcome == "violation":
        issued = db.execute("SELECT 1 FROM commands WHERE call_id=? AND kind='transfer'", (event.call_id,)).fetchone()
        if not issued:
            for kind in ("pause", "transfer"):
                request_command(db, f"{event.call_id}/{kind}", decision_id, kind)


def audit_receipt(db: sqlite3.Connection, event: Receipt) -> None:
    if event.kind not in {"turn", "verification", "loan"}:
        return
    known = timeline(db, event.call_id, event.sequence)
    turns = tuple(e for e in known if e.kind == "turn")
    if event.kind == "turn":
        for finding in credential_findings(turns):
            publish(db, event, finding)
    agent_turns = [t for t in turns if t.payload.speaker == "agent"]
    if event.kind in {"turn", "verification"}:
        for turn in agent_turns:
            span = disclosure_span(turn)
            if span:
                if event.kind == "verification" or turn.event_id == event.event_id:
                    records = tuple(e for e in known if e.kind == "verification")
                    publish(db, event, disclosure(turn, span, records))
                break
    if event.kind in {"turn", "loan"}:
        for turn in agent_turns if event.kind == "loan" else [event]:
            if turn.payload.speaker != "agent":
                continue
            values = quotes(turn.payload.text)
            if values and disclosure_span(turn) is not None:
                records = installment_evidence(db, event.call_id, turn.payload.turn_id, event.sequence)
                publish(db, event, accuracy(turn, values, records))


def live_feed(db: sqlite3.Connection, call_id: str) -> dict | None:
    """Read one consistent snapshot of the published timeline, including later resolutions."""
    call = db.execute("SELECT audit_version FROM calls WHERE call_id=?", (call_id,)).fetchone()
    if not call or call[0] != RULE_VERSION:
        return None
    receipts = timeline(db, call_id)
    rows = db.execute("""SELECT d.decision_id,d.finding_id,d.previous_id,d.policy,d.outcome,d.reason,d.turn_ids,
                                d.evidence_ids,d.decision_ms,d.through_sequence,l.cause_event,l.spans
                         FROM decisions d JOIN live_findings l USING(decision_id)
                         WHERE d.call_id=? ORDER BY d.through_sequence,d.rowid""", (call_id,))
    alerts = []
    for identity, root, prior, policy, outcome, reason, turns, evidence, at, sequence, cause, spans in rows:
        if outcome == "permitted" and prior is None:
            continue
        alerts.append({"alert_id": identity, "finding_id": root, "previous_id": prior, "policy": policy,
                       "outcome": outcome, "reason": reason, "turn_ids": json.loads(turns),
                       "evidence_ids": json.loads(evidence), "decision_ms": at, "through_sequence": sequence,
                       "cause_event": cause, "trigger_event": receipts[sequence-1].event_id, "spans": json.loads(spans)})
    commands = [dict(kind=kind, decision_id=did) for kind, did in db.execute(
        "SELECT kind,decision_id FROM commands WHERE call_id=? ORDER BY rowid", (call_id,))]
    return {"call_id": call_id, "audit_version": call[0], "completed": any(e.kind == "completed" for e in receipts),
            "alerts": alerts, "commands": commands, "receipts": [e.wire() for e in receipts],
            "handoff": handoff_record(db, call_id)}
