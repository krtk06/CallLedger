"""Score observed effects against the independent ordered handoff expectations."""

import json

from .call_control import handoff_record
from .fixtures import ROOT
from .handoff_samples import BRANCHES, handoff_fixture
from .journaling import timeline
from .simulator import deliver


def evaluate_handoffs(db, seed):
    expected = json.loads((ROOT / "evaluator/handoffs-v1.json").read_text(encoding="utf-8"))
    if set(expected) != set(BRANCHES):
        raise ValueError("Incomplete handoff expectations")
    results = {}
    for branch, actions in expected.items():
        fixture = handoff_fixture(branch, seed)
        for event in fixture.events:
            deliver(db, fixture.call, event)
        before = handoff_record(db, fixture.call.call_id)
        for event in fixture.events:
            deliver(db, fixture.call, event)
        state = handoff_record(db, fixture.call.call_id)
        observed = [e["action"] for e in state["trace"]]
        spoken = [e.payload.turn_id for e in timeline(db, fixture.call.call_id) if e.kind == "turn"]
        passed = (before == state and actions == observed and spoken == ["t1", "t2"] and
                  state["cause_event"] == fixture.events[1].event_id and state["transfer_attempts"] == 1 and
                  state["callbacks"] == int("callback_accepted" in actions) and
                  state["operator_connected"] == (branch == "answered") and state["queued"] == (branch == "unavailable-wait"))
        results[branch] = {"passed": passed, "observed": observed, "call_id": fixture.call.call_id,
                           "transfer_attempts": state["transfer_attempts"], "callbacks": state["callbacks"]}
    return {"branches": results, "passed": all(r["passed"] for r in results.values())}
