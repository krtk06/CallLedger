"""Matched release comparisons and distinct-call monitoring summaries."""

from collections import Counter, defaultdict
from hashlib import sha256
import json

from .final_assessment import POLICIES
from .journaling import timeline
from .live import RULE_VERSION

DEFINITIVE = {"permitted", "violation"}
COMPARE_LABELS = {
    "new": "New violation", "persistent": "Persistent violation", "resolved": "Resolved violation",
    "clear": "Clear in both releases", "missing": "Missing pair", "uncertain": "Uncertain comparison",
}


def facts_key(receipts, loan_id, installment_id) -> str:
    records = set()
    verification = set()
    for event in receipts:
        if event.kind == "verification":
            fact = event.payload
            verification.add((fact.effective_ms, fact.successful, fact.complete_history))
        if event.kind != "loan":
            continue
        fact = event.payload
        if loan_id is not None and (fact.loan_id, fact.installment_id) != (loan_id, installment_id):
            continue
        amounts = []
        for value in (fact.scheduled, fact.paid, fact.balance):
            whole, _, fraction = value.partition(".")
            digits = fraction.rstrip("0")
            amounts.append((whole.lstrip("0") or "0") + (f".{digits}" if digits else ""))
        records.add((fact.loan_id, fact.installment_id, fact.valid_from, fact.valid_until,
                     fact.currency, fact.due_date, *amounts))
    material = json.dumps([loan_id, installment_id, sorted(records), sorted(verification)], ensure_ascii=False)
    return sha256(material.encode("utf-8")).hexdigest()


def compare_outcome(before: str, after: str) -> str:
    if before not in DEFINITIVE or after not in DEFINITIVE:
        return "uncertain"
    if before == after:
        return "persistent" if before == "violation" else "clear"
    return "new" if after == "violation" else "resolved"


def release_names(db, *, paired: bool) -> list[str]:
    source = "JOIN paired_runs p USING(call_id)" if paired else (
        "LEFT JOIN paired_runs p USING(call_id) JOIN final_jobs j USING(call_id)"
    )
    clause = "" if paired else "WHERE p.call_id IS NULL AND c.started_utc IS NOT NULL AND c.audit_version=?"
    args = () if paired else (RULE_VERSION,)
    return [row[0] for row in db.execute(f"SELECT DISTINCT c.agent_release FROM calls c {source} {clause} ORDER BY 1", args)]


def comparison(db, baseline: str, candidate: str, policy: str) -> list[dict]:
    if baseline == candidate or policy not in POLICIES:
        raise ValueError("Choose two different releases and a policy.")
    rows = db.execute("""SELECT c.call_id,c.scenario,c.agent_release,c.audit_version,c.loan_id,c.installment_id,p.replay_key,
                                j.requested,j.published,f.body
                         FROM paired_runs p JOIN calls c USING(call_id)
                         LEFT JOIN final_jobs j USING(call_id)
                         LEFT JOIN final_reports f ON f.call_id=c.call_id AND f.generation=j.published
                         WHERE c.agent_release IN (?,?) ORDER BY c.scenario,c.call_id""", (baseline, candidate))
    groups = defaultdict(lambda: {baseline: [], candidate: []})
    for key, scenario, release, rules, loan, installment, replay, requested, published, body in rows:
        document = json.loads(body) if body and requested == published else None
        cutoff = document["through_sequence"] if document else None
        facts = facts_key(timeline(db, key, cutoff), loan, installment)
        group = groups[(scenario, rules, replay, facts)]
        outcome = document["policies"][policy]["outcome"] if document else "pending"
        group[release].append({"call_id": key, "outcome": outcome})
    pairs = []
    for (scenario, rules, replay, facts), group in sorted(groups.items()):
        before, after = group[baseline], group[candidate]
        if not before or not after:
            classification = "missing"
        elif len(before) != 1 or len(after) != 1:
            classification = "uncertain"
        else:
            classification = compare_outcome(before[0]["outcome"], after[0]["outcome"])
        pairs.append({"scenario": scenario, "rules": rules, "replay": replay, "facts": facts,
                      "baseline": before, "candidate": after, "classification": classification})
    return pairs


def observed_trends(db, start: str, end: str, release: str = "") -> list[dict]:
    rows = db.execute("""SELECT c.call_id,c.agent_release,c.language,c.scenario,c.started_utc,f.body,
                                j.requested=j.published,
                                (SELECT group_concat(DISTINCT d.policy) FROM decisions d
                                 JOIN live_findings l USING(decision_id) WHERE d.call_id=c.call_id
                                 AND d.outcome IN ('flagged','violation'))
                         FROM calls c JOIN final_jobs j USING(call_id)
                         LEFT JOIN paired_runs p USING(call_id)
                         LEFT JOIN final_reports f ON f.call_id=c.call_id AND f.generation=j.published
                         WHERE p.call_id IS NULL AND c.audit_version=? AND c.started_utc IS NOT NULL
                           AND (?='' OR substr(c.started_utc,1,10)>=?) AND (?='' OR substr(c.started_utc,1,10)<=?)
                           AND (?='' OR c.agent_release=?)
                         ORDER BY c.started_utc,c.call_id""", (RULE_VERSION, start, start, end, end, release, release))
    groups = defaultdict(list)
    for key, name, language, scenario, started, body, ready, live_flags in rows:
        doc = json.loads(body) if body else None
        flagged = set((live_flags or "").split(","))
        outcomes = {p: doc["policies"][p]["outcome"] for p in POLICIES} if doc else dict.fromkeys(POLICIES, "pending")
        for policy, outcome in outcomes.items():
            groups[(name, policy)].append({"call_id": key, "scenario": scenario, "date": started[:10],
                                          "language": language, "outcome": outcome if ready else "pending",
                                          "flagged": policy in flagged or outcome == "violation"})
    # Return zero rows with explicit denominators for releases outside the selected dates.
    result = []
    names = [release] if release else release_names(db, paired=False)
    for name in names:
        for policy in POLICIES:
            calls = groups[(name, policy)]
            affected = sum(c["flagged"] for c in calls)
            assessed = sum(c["outcome"] in DEFINITIVE for c in calls)
            eligible = len(calls)
            result.append({"release": name, "policy": policy, "eligible": eligible, "flagged": affected,
                           "assessed": assessed, "affected_rate": affected/eligible if eligible else None,
                           "coverage": assessed/eligible if eligible else None,
                           "languages": dict(Counter(c["language"] for c in calls)), "calls": calls})
    return result
