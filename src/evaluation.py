"""Evaluator-only clean references and labels for the contract fixtures."""

from dataclasses import asdict
from decimal import Decimal
from itertools import product
import json
import sqlite3

from .fixtures import DELIVERY, ROOT, SCENARIOS, installment_evidence, scenario
from .ingestion import accept
from .journaling import timeline
from .live import RULE_VERSION, live_feed


def expectation(manifest: dict, key: str, verification: str, loan: str) -> dict:
    accuracy = "accuracy_mismatch" if manifest["cases"][key]["mismatches"] else "accuracy_match"
    labels = {}
    for field in ("expected_alert_turns", "expected_final_outcomes"):
        table = manifest[field]
        labels[field] = {"disclosure": table["disclosure"][verification], "accuracy": table[accuracy][loan],
                         "credentials": table["credentials"]}
    return {**labels, "expected_interventions": manifest["expected_interventions"]}


def check_matrix(db: sqlite3.Connection, seed: int | None, focus: tuple[str, str, str] | None = None) -> dict:
    manifest = json.loads((ROOT / "evaluator/expectations-v1.json").read_text(encoding="utf-8"))
    if manifest["version"] != 1 or set(manifest["cases"]) != set(SCENARIOS):
        raise ValueError("Unexpected evaluator manifest version or scenario set")
    failures = []
    count = 0
    variants = (focus,) if focus is not None else product(SCENARIOS, DELIVERY, DELIVERY)
    for key, verification, loan in variants:
        fixture = scenario(key, verification, loan, seed)
        for event in fixture.events:
            accept(db, fixture.call, event)
        receipts = timeline(db, fixture.call.call_id)
        case = manifest["cases"][key]
        truth = manifest["reference_installments"][case["record"]]
        expected_turns = [{**t, "text": t.get("text", case["text"])} for t in manifest["reference_turns"]]
        turns = [{"turn_id": e.payload.turn_id, "speaker": e.payload.speaker, "at_ms": e.occurred_ms,
                  "text": e.payload.text} for e in receipts if e.kind == "turn"]
        checks = {"transcript": turns == expected_turns,
                  "completion": [(e.occurred_ms, e.received_ms) for e in receipts if e.kind == "completed"]
                  == [(manifest["complete_ms"], manifest["complete_ms"])]}
        for kind, delivery in (("verification", verification), ("loan", loan)):
            expected_at = manifest["receipt_ms"][kind][delivery]
            arrived = [e for e in receipts if e.kind == kind]
            checks[kind + "_delivery"] = [e.received_ms for e in arrived] == ([] if expected_at is None else [expected_at])
            if arrived:
                expected_fact = truth if kind == "loan" else manifest["reference_verification"]
                actual = asdict(arrived[0].payload)
                checks[kind + "_fact"] = all(actual[k] == v for k, v in expected_fact.items())
        candidates = installment_evidence(db, fixture.call.call_id, "t3", receipts[-1].sequence)
        checks["applicability"] = len(candidates) == int(loan != "absent")
        if candidates:
            record = candidates[0].payload
            mismatches = []
            if record.amount_for(case["quote_type"]) != Decimal(case["amount"]):
                mismatches.append("amount")
            if record.due_date != case["date"]:
                mismatches.append("date")
            checks["quote"] = mismatches == case["mismatches"]
        live = scenario(key, verification, loan, seed, audit_version=RULE_VERSION)
        for event in live.events:
            accept(db, live.call, event)
        oracle = expectation(manifest, key, verification, loan)
        feed = live_feed(db, live.call.call_id)
        for policy in ("disclosure", "accuracy"):
            decisions = db.execute("""SELECT outcome FROM decisions WHERE call_id=? AND policy=?
                                      ORDER BY through_sequence""", (live.call.call_id, policy)).fetchall()
            latest = oracle["expected_final_outcomes"][policy]
            checks[policy + "_latest"] = bool(decisions) and decisions[-1][0] == (
                "flagged" if latest == "inconclusive" else latest)
            first_alerts = [a["turn_ids"][-1] for a in feed["alerts"]
                            if a["policy"] == policy and a["previous_id"] is None]
            checks[policy + "_alert_turns"] = first_alerts == oracle["expected_alert_turns"][policy]
        checks["control_intents"] = feed["commands"] == oracle["expected_interventions"]
        for check, passed in checks.items():
            if not passed:
                failures.append(f"{key}/{verification}/{loan}: {check}")
        count += 1
    result = {"variants": count, "failures": failures, "passed": not failures}
    if focus is not None:
        result["scenario"], result["verification"], result["loan"] = focus
        result["oracle"] = expectation(manifest, *focus)
    return result
