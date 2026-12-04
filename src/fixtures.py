"""Build auditor deliveries from versioned source facts and simulator inputs."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
from uuid import NAMESPACE_URL, uuid5

from .contracts import Call, LoanFact, Receipt, Turn, Verification
from .journaling import timeline


ROOT = Path(__file__).resolve().parents[1] / "fixtures"
DELIVERY = ("on-time", "delayed", "absent")
SCENARIOS = ("a", "b", "c", "d")


@dataclass(frozen=True)
class Replay:
    call: Call
    events: tuple[Receipt, ...]


def scenario(key: str, verification: str, loan: str, seed: int | None = None, *, audit_version: str | None = None) -> Replay:
    config = json.loads((ROOT / "contracts/replays-v1.json").read_text(encoding="utf-8"))
    if config["version"] != 1 or key not in config["scenarios"] or verification not in DELIVERY or loan not in DELIVERY:
        raise ValueError("Unsupported replay or delivery variant")
    item = config["scenarios"][key]
    context = config["loan_context"][item["source"]]
    identity = f"yubi/v1/{key}/{verification}/{loan}/{42 if seed is None else seed}"
    if audit_version is not None:
        identity += "/" + audit_version
    call_id = str(uuid5(NAMESPACE_URL, identity))
    call = Call(call_id, f"repayment-{key}", config["language"], config["agent_release"],
                audit_version or config["audit_version"], config["started_utc"], context["loan_id"], context["installment_id"])
    # Slot order is the deterministic tiebreaker for simultaneous deliveries.
    slots = [
        ("intro", "turn", 0, 0, Turn("t1", 1, "agent", config["opening"])),
        ("reply", "turn", 1000, 1000, Turn("t2", 2, "borrower", config["reply"])),
        ("quote", "turn", 5000, 5000, Turn("t3", 3, "agent", item["text"])),
        ("end", "completed", 9000, 9000, None),
    ]
    if verification != "absent":
        slots.append(("verification", "verification", 3000, 3000 if verification == "on-time" else 8000,
                      Verification(True, 3000, "synthetic/verification-v1", True)))
    if loan != "absent":
        if item["source"] == "fineract":
            snapshot = json.loads((ROOT / "sources/fineract-schedule-v1.json").read_text(encoding="utf-8"))
            period = snapshot["periods"][0]
            values = dict(currency=snapshot["currency"], due_date=date(*period["dueDate"]).isoformat(),
                          scheduled=period["totalDueForPeriod"], paid=period["totalPaidForPeriod"],
                          balance=period["totalOutstandingForPeriod"], source=snapshot["source"])
        else:
            values = config["synthetic_fact"]
        slots.append(("installment", "loan", 0, 2000 if loan == "on-time" else 8000, LoanFact(**context, **values)))
    slots.sort(key=lambda slot: slot[3])
    events = tuple(Receipt(f"{call_id}/{suffix}", call_id, seq, kind, at, received, payload)
                   for seq, (suffix, kind, at, received, payload) in enumerate(slots, 1))
    return Replay(call, events)


def installment_evidence(db: sqlite3.Connection, call_id: str, turn_id: str, through_sequence: int) -> tuple[Receipt, ...]:
    """Return all visible, applicable candidates, including overlapping records."""
    known = timeline(db, call_id, through_sequence)
    turn = next((e for e in known if e.kind == "turn" and e.payload.turn_id == turn_id), None)
    if turn is None:
        raise ValueError("Turn unavailable at receipt cutoff")
    return effective_installments(db, call_id, turn.occurred_ms, known)


def effective_installments(db, call_id: str, at_ms: int, known: tuple[Receipt, ...]) -> tuple[Receipt, ...]:
    start, loan, installment = db.execute(
        "SELECT started_utc,loan_id,installment_id FROM calls WHERE call_id=?", (call_id,)).fetchone()
    if start is None:
        return ()
    day = (datetime.fromisoformat(start) + timedelta(milliseconds=at_ms)).date().isoformat()
    return tuple(e for e in known if e.kind == "loan" and e.payload.loan_id == loan
                 and e.payload.installment_id == installment and e.payload.valid_from <= day < e.payload.valid_until)
