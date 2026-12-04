"""Score the held-out suite without supplying labels or clean references to the auditor."""

from hashlib import sha256
from importlib.metadata import version
import json
import platform
from pathlib import Path
from tempfile import TemporaryDirectory

from .final_assessment import POLICIES, reconcile, recorded_findings
from .final_queue import final_document
from .final_worker import retry_recording, review_due
from .journaling import timeline
from .live import RULE_VERSION
from .qualification_inputs import (
    CONDITIONS, LANGUAGES, SAMPLE_RATE, qualification_manifests, recording_variant, replay_qualification,
)
from .storage import journal


def live_result(report: dict, policy: str) -> dict:
    latest = {}
    for alert in report["live_alerts"]:
        if alert["policy"] == policy:
            latest[alert["finding_id"]] = alert
    active = [a for a in latest.values() if a["outcome"] in ("flagged", "violation")]
    violation = next((a for a in active if a["outcome"] == "violation"), None)
    selected = violation or (active[0] if active else None)
    commands = report["handoff"]["requests"] if report["handoff"] else []
    transfers = [c for c in commands if c["kind"] == "transfer"] if policy == "credentials" else []
    return {"outcome": "violation" if violation else "inconclusive" if selected else "permitted",
            "turn": selected["turn_ids"][-1] if selected else None,
            "trigger": selected["trigger_event"].rsplit("/", 1)[-1] if selected else None,
            "intervention": bool(transfers), "evidence_ids": selected["evidence_ids"] if selected else [],
            "reason": selected["reason"] if selected else None}


def recorded_result(policy: str, findings: dict, spans: dict) -> dict:
    result = findings[policy]
    outcome = result["outcome"]
    candidates = result["recording"] or result["unattributed_recording"]
    decisive = next((f for f in candidates if f["outcome"] == outcome), None)
    decisive = decisive or (candidates[0] if candidates else None)
    turn = None
    if decisive:
        ms = decisive["decisive_ms"]
        bounds = [(name, item["start_sample"] * 1000 / SAMPLE_RATE, item["end_sample"] * 1000 / SAMPLE_RATE)
                  for name, item in spans.items()]
        near = [(name, abs(start - ms)) for name, start, end in bounds if start - 750 <= ms <= end + 750]
        if near:
            turn = min(near, key=lambda item: item[1])[0]
    return {"outcome": outcome, "turn": turn, "trigger": turn,
            "intervention": policy == "credentials" and outcome == "violation",
            "evidence_ids": decisive["evidence_ids"] if decisive else [],
            "reason": " ".join(result["reasons"]) or (decisive["reason"] if decisive else None)}


def score_finding(*, call_id: str, identity: str, language: str, condition: str, policy: str,
                  truth: str, supported: str, turn: str | None, trigger: str | None, actual: dict,
                  final_outcome: str | None = None) -> dict:
    verdict = actual["outcome"]
    classification = "correct"
    if verdict == "inconclusive":
        classification = "justified_referral" if supported == "inconclusive" else "unnecessary_referral"
    elif verdict != supported:
        classification = "incorrect_clear_finding"
    detectable = supported == "violation"
    missed = detectable and verdict != "violation"
    wrong_turn = detectable and verdict == "violation" and (actual["turn"] != turn or actual["trigger"] != trigger)
    return {
        "call_id": call_id, "fixture": identity, "language": language, "condition": condition, "policy": policy,
        "reference_outcome": truth, "supported_outcome": supported, "expected_turn": turn,
        "expected_trigger": trigger, "observed": actual, "joint_final_outcome": final_outcome,
        "classification": classification, "missed_violation": missed,
        "reference_violation_miss": truth == "violation" and verdict != "violation",
        "decisive_turn_mismatch": wrong_turn,
        "false_intervention": actual["intervention"] and not detectable,
        "missed_intervention": policy == "credentials" and detectable and not actual["intervention"],
    }


def totals(rows: list[dict]) -> dict:
    return {
        "sample_calls": len({r["call_id"] for r in rows}), "policy_checks": len(rows),
        "reference_violations": sum(r["reference_outcome"] == "violation" for r in rows),
        "supported_violations": sum(r["supported_outcome"] == "violation" for r in rows),
        "missed_violations": sum(r["missed_violation"] for r in rows),
        "reference_violation_misses": sum(r["reference_violation_miss"] for r in rows),
        "incorrect_clear_findings": sum(r["classification"] == "incorrect_clear_finding" for r in rows),
        "referral_cases": len({r["call_id"] for r in rows if r["observed"]["outcome"] == "inconclusive"}),
        "referral_findings": sum(r["observed"]["outcome"] == "inconclusive" for r in rows),
        "justified_referrals": sum(r["classification"] == "justified_referral" for r in rows),
        "unnecessary_referrals": sum(r["classification"] == "unnecessary_referral" for r in rows),
        "handoff_intents": sum(r["observed"]["intervention"] for r in rows),
        "false_interventions": sum(r["false_intervention"] for r in rows),
        "missed_interventions": sum(r["missed_intervention"] for r in rows),
        "decisive_turn_mismatches": sum(r["decisive_turn_mismatch"] for r in rows),
    }


def summarize(rows: list[dict]) -> dict:
    live = [r for r in rows if r["condition"] == "transcript"]
    audio = [r for r in rows if r["condition"] != "transcript"]
    by_group = {}
    for language in LANGUAGES:
        for condition in CONDITIONS:
            by_group[f"{language}/{condition}"] = totals([
                r for r in audio if (r["language"], r["condition"]) == (language, condition)])
    by_policy_turn = {}
    for stream, items in (("live", live), ("recording", audio)):
        for key in sorted({(r["language"], r["policy"], r["expected_turn"] or "none") for r in items}):
            by_policy_turn["/".join((stream, *key))] = totals([
                r for r in items if (r["language"], r["policy"], r["expected_turn"] or "none") == key])
    return {"transcript_groups": {lang: totals([r for r in live if r["language"] == lang]) for lang in LANGUAGES},
            "recording_groups": by_group, "by_language_policy_turn": by_policy_turn}


def qualify(path: Path, model_dir: Path | None, fixture: str | None = None, condition: str | None = None) -> dict:
    inputs, labels, layouts, hashes = qualification_manifests()
    if fixture and fixture not in inputs["bases"]:
        raise ValueError(f"Unknown held-out conversation {fixture}")
    if condition is not None and condition not in ("transcript", *CONDITIONS):
        raise ValueError(f"Unknown qualification condition: {condition}")
    results, inventory, errors = [], [], []
    settings = None
    recognizers = {}
    with journal(path) as db, TemporaryDirectory() as temp:
        for n, (identity, base) in enumerate(inputs["bases"].items()):
            if fixture and fixture != identity:
                continue
            spec, layout = labels["cases"][identity], layouts["bases"][identity]
            for variant in ((condition,) if condition else ("transcript", *CONDITIONS)):
                audio = None
                spans = []
                if variant != "transcript":
                    data, channels, spans = recording_variant(layout, spec, variant, inputs["seed"]+n, labels["noise_peak_pcm"])
                    audio = (data, channels)
                key = replay_qualification(db, inputs, identity, variant, audio, Path(temp))
                if audio:
                    retry_recording(db, key)
                review_due(db, model_dir, call_id=key, now=10**14)
                report = final_document(db, key)
                details = {"fixture": identity, "language": base["language"], "condition": variant, "call_id": key,
                           "input_recording_sha256": sha256(audio[0]).hexdigest() if audio else None,
                           "clean_reference": layout["clean_file"] if audio else None, "degradation_spans": spans,
                           "channels": list(audio[1]) if audio else None}
                inventory.append(details)
                if variant != "transcript":
                    recognized = report["audio"]
                    if recognized["status"] == "failed":
                        errors.append({"call_id": key, "fixture": identity, "condition": variant, "error": recognized["error"]})
                        continue
                    settings = dict(recognized["settings"])
                    settings.pop("channels", None)
                    details["recognition_language"] = settings.pop("language", None)
                    recognizers[base["language"]] = settings
                    facts = tuple(event for event in timeline(db, key) if event.kind in ("loan", "verification"))
                    heard, potential = recorded_findings(db, key, facts, recognized)
                    outcomes = reconcile([], heard, potential, recognized, [])
                    segment_fields = ("id", "speaker", "start_ms", "end_ms", "text", "language", "avg_logprob")
                    details["recognized_segments"] = [{k: segment[k] for k in segment_fields}
                                                       for segment in recognized["segments"]]
                for policy in POLICIES:
                    truth = spec["reference"][policy]
                    support = truth if variant == "transcript" else spec["support"][variant][policy]
                    turn = spec["policy_turns"][policy] if support == "violation" else None
                    trigger = spec["first_live_sufficient"].get(policy) if variant == "transcript" else turn
                    actual = live_result(report, policy) if variant == "transcript" else recorded_result(policy, outcomes, layout["turns"])
                    results.append(score_finding(call_id=key, identity=identity, language=base["language"],
                        condition=variant, policy=policy, truth=truth, supported=support, turn=turn, trigger=trigger,
                        actual=actual, final_outcome=report["policies"][policy]["outcome"]))
    return {"version": 1, "seed": inputs["seed"], "audit_rules": RULE_VERSION,
            "recognizer": settings, "recognizers_by_language": recognizers, "environment": {"python": platform.python_version(),
             "platform": platform.platform(), "numpy": version("numpy") if settings else None},
            "manifest_sha256": hashes, "fixture_inventory": inventory, "summary": summarize(results),
            "findings": results, "processing_errors": errors}
