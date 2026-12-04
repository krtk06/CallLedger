"""A referral is stable by call and policy. Reviewers assess a specific report revision."""

import sqlite3

from .final_assessment import POLICIES
from .final_queue import final_document, wall_ms
from .journaling import write_transaction

ASSESSMENTS = {"violation": "Violation confirmed", "permitted": "Permitted", "inconclusive": "Still inconclusive"}


class ReviewConflict(ValueError):
    """The reviewer must see newer evidence or an intervening assessment before saving."""


def review_queue(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute("""SELECT p.call_id,p.policy,c.scenario,c.agent_release,p.first_revision,
                                EXISTS(SELECT 1 FROM reviewer_assessments a WHERE a.call_id=p.call_id AND a.policy=p.policy)
                         FROM final_case_policies p JOIN calls c USING(call_id)
                         ORDER BY 6,p.call_id,p.policy""")
    return [{"call_id": key, "policy": policy, "scenario": scenario, "release": release,
             "first_revision": first, "assessed": bool(assessed)}
            for key, policy, scenario, release, first, assessed in rows]


def focus_turn(report: dict, policy: str) -> tuple[str | None, int | None]:
    finding = report["policies"][policy]
    unresolved = [item for item in finding["transcript"] if item["outcome"] == "inconclusive"]
    violations = [item for item in finding["transcript"] if item["outcome"] == "violation"]
    disputed = {turn for item in (unresolved or violations or finding["transcript"]) for turn in item["turn_ids"]}
    if not disputed:
        disputed = {turn for item in finding["live_reconciliation"] for turn in item["turn_ids"]}
    turns = report["turns"]
    audio = report["audio"] or {}
    recorded_ids = {turn for item in finding["recording"] + finding["unattributed_recording"]
                    for turn in item["turn_ids"]}
    recorded = [s for s in audio.get("segments", []) if s["id"] in recorded_ids]
    recording_ms = recorded[-1]["start_ms"] if recorded else None
    turn = next((t for t in reversed(turns) if t["payload"]["speaker"] == "agent"
                 and t["payload"]["turn_id"] in disputed), None)
    if turn is None and recording_ms is not None and turns:
        turn = min(turns, key=lambda t: abs(t["occurred_ms"] - recording_ms))
    if turn is None and turns:
        turn = turns[0]
    if turn is None:
        return None, recording_ms
    audio_at = turn["payload"]["audio_start_ms"]
    if audio_at is None:
        audio_at = recording_ms if recording_ms is not None else turn["occurred_ms"]
    return turn["event_id"], audio_at


def case_context(db: sqlite3.Connection, call_id: str, policy: str | None = None) -> dict | None:
    referrals = dict(db.execute("SELECT policy,first_revision FROM final_case_policies WHERE call_id=?", (call_id,)))
    if not referrals:
        return None
    available = tuple(name for name in POLICIES if name in referrals)
    chosen = policy or available[0]
    if chosen not in referrals:
        return None
    first = final_document(db, call_id, referrals[chosen])
    latest = final_document(db, call_id)
    assessment = [dict(version=v, report_revision=r, outcome=o, note=n, saved_ms=t)
                  for v, r, o, n, t in db.execute("""SELECT version,report_revision,outcome,note,saved_ms
                      FROM reviewer_assessments WHERE call_id=? AND policy=? ORDER BY version DESC""", (call_id, chosen))]
    target, at = focus_turn(first, chosen)
    return {"policy": chosen, "available": available, "original": first, "latest": latest,
            "assessments": assessment, "target": target, "audio_ms": at}


def save_assessment(db: sqlite3.Connection, call_id: str, policy: str, report_revision: int,
                    expected_version: int, outcome: str, note: str) -> int:
    note = note.strip()
    if outcome not in ASSESSMENTS or len(note) > 2000 or not 0 <= expected_version < 2**63-1:
        raise ValueError("Choose a decision and enter at most 2,000 characters.")
    with write_transaction(db):
        if not db.execute("SELECT 1 FROM final_case_policies WHERE call_id=? AND policy=?", (call_id, policy)).fetchone():
            raise LookupError("No review finding exists for this call and policy.")
        latest = final_document(db, call_id)
        row = db.execute("""SELECT version,report_revision,outcome,note FROM reviewer_assessments
                             WHERE call_id=? AND policy=? ORDER BY version DESC LIMIT 1""", (call_id, policy)).fetchone()
        if row and row[1:] == (report_revision, outcome, note):
            return row[0]
        current = row[0] if row else 0
        if report_revision != latest["revision"] or expected_version != current:
            raise ReviewConflict("This case changed. Reopen it to see the latest evidence and assessment.")
        version = current + 1
        db.execute("INSERT INTO reviewer_assessments VALUES (?,?,?,?,?,?,?)",
                   (call_id, policy, version, report_revision, outcome, note, wall_ms()))
        return version
