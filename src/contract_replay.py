"""Inspectable contract playback. Decision examples are explicitly scripted."""

from dataclasses import asdict
from pathlib import Path

from .audit_trail import Decision, decision_snapshot, save_decision
from .fixtures import Replay, scenario
from .ingestion import accept
from .storage import journal


def persist_fixture(db, fixture: Replay) -> None:
    for receipt in fixture.events:
        accept(db, fixture.call, receipt)


def worked_replay(path: Path, seed: int | None) -> dict:
    fixture = scenario("a", "delayed", "on-time", seed)
    call_id = fixture.call.call_id
    with journal(path) as db:
        events = fixture.events
        quote = next(e for e in events if e.kind == "turn" and e.payload.turn_id == "t3")
        success = next(e for e in events if e.kind == "verification")
        initial = Decision(call_id + "/live", call_id, "disclosure", "flagged", "Verification evidence unavailable",
                           ("t3",), (quote.event_id,), quote.received_ms, quote.sequence)
        revised = Decision(call_id + "/revision", call_id, "disclosure", "permitted", "Success effective before disclosure",
                           ("t3",), (quote.event_id, success.event_id), success.received_ms, success.sequence,
                           initial.decision_id)
        examples = {d.through_sequence: d for d in (initial, revised)}
        for event in events:
            accept(db, fixture.call, event)
            decision = examples.get(event.sequence)
            if decision is None:
                continue
            save_decision(db, decision)
        snapshots = [decision_snapshot(db, d.decision_id) for d in (initial, revised)]
    return {"scope": "scripted contract example", "call": asdict(fixture.call), "snapshots": snapshots}
