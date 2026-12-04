"""Score live decisions at the receipt that made each result observable."""

from collections import Counter
import json
import sqlite3

from .fixtures import ROOT
from .ingestion import accept
from .live import live_feed
from .live_samples import conversation


def evaluate_live(db: sqlite3.Connection, seed: int | None) -> dict:
    labels = json.loads((ROOT / "evaluator/live-alerts-v1.json").read_text(encoding="utf-8"))
    failures = []
    groups = {}
    for name, expected in labels.items():
        fixture = conversation(name, seed)
        scores = groups.setdefault(fixture.call.language, {"calls": 0, "missed_violations": 0, "false_interventions": 0})
        scores["calls"] += 1
        observed = []
        for event in fixture.events:
            accept(db, fixture.call, event)
            feed = live_feed(db, fixture.call.call_id)
            for alert in feed["alerts"]:
                if alert["through_sequence"] == event.sequence:
                    cause = alert["turn_ids"][-1]
                    observed.append([int(cause[1:]), alert["policy"], alert["outcome"], event.event_id.split("/")[-1]])
        reference = [[turn, policy, outcome, "verification" if name.endswith("-early") and outcome == "violation"
                      else f"t{turn}"] for turn, policy, outcome in expected]
        required = Counter(tuple(x) for x in reference if x[2] == "violation")
        delivered = Counter(tuple(x) for x in observed if x[2] == "violation")
        scores["missed_violations"] += sum((required - delivered).values())
        qualifies = any(p == "credentials" and o == "violation" for _, p, o in expected)
        commands = [c["kind"] for c in feed["commands"]]
        scores["false_interventions"] += int(bool(commands) and not qualifies)
        if observed != reference or commands != (["pause", "transfer"] if qualifies else []):
            failures.append({"scenario": name, "expected": reference, "observed": observed, "commands": commands})
    return {"by_language": groups, "failures": failures, "passed": not failures}
