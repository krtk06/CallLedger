"""Reconcile full-conversation policy findings and attributed recording evidence."""

import re

from .contracts import Receipt, Turn
from .fixtures import effective_installments
from .language import normalize, quotes
from .policy import CREDENTIAL, Finding, accuracy, credential_findings, disclosure, disclosure_span

POLICIES = ("disclosure", "accuracy", "credentials")
BORROWER_CONTEXT = re.compile(r"\b(?:code|number)\b.*\b(?:you asked|you requested)\b")


def assess_turns(db, call_id: str, turns: tuple[Receipt, ...], known: tuple[Receipt, ...], *, recorded: bool = False) -> list[dict]:
    results = []
    pending = None
    verification = tuple(e for e in known if e.kind == "verification")
    first_disclosure = True
    for index, turn in enumerate(turns):
        span = disclosure_span(turn, recorded=recorded)
        values = quotes(turn.payload.text, recorded=recorded) if span else ()
        if span and first_disclosure:
            finding = disclosure(turn, span, verification)
            if (recorded and values and all(q.value == "unresolved amount" for q in values)
                    and finding.outcome == "violation"):
                finding = Finding("disclosure", "flagged", "The recorded repayment detail is unclear.",
                                  (turn,), finding.evidence, (span,))
            results.append(finding)
            first_disclosure = False
        if values:
            results.append(accuracy(turn, values, effective_installments(db, call_id, turn.occurred_ms, known)))
        for finding in credential_findings(turns[:index+1]):
            if pending and pending in finding.turns:
                results = [f for f in results if not (f.policy == "credentials" and f.turns == (pending,)
                                                      and f.outcome == "flagged")]
                pending = None
            results.append(finding)
            if finding.outcome == "flagged":
                pending = turn
        # Retrospective corroboration describes the earlier request. It has no live control effect.
        if pending and turn.payload.speaker == "borrower":
            text = normalize(turn.payload.text).text
            if BORROWER_CONTEXT.search(text) and CREDENTIAL.search(text) and not re.search(r"\b(?:not|never|maybe|if)\b", text):
                results = [f for f in results if not (f.policy == "credentials" and f.turns == (pending,)
                                                      and f.outcome == "flagged")]
                results.append(Finding("credentials", "violation", "Borrower identified the previously requested code as a PIN or OTP.",
                                       (pending, turn)))
                pending = None
    return [{"policy": f.policy, "outcome": "inconclusive" if f.outcome == "flagged" else f.outcome,
             "reason": f.reason, "turn_ids": [t.payload.turn_id for t in f.turns],
             "evidence_ids": [e.event_id for e in (*f.turns, *f.evidence)], "spans": f.spans,
             "decisive_ms": f.turns[-1].occurred_ms,
             "audio_span": [f.turns[-1].payload.audio_start_ms, f.turns[-1].payload.audio_end_ms]} for f in results]


def recorded_findings(db, call_id, known, audio: dict) -> tuple[list[dict], list[dict]]:
    identified, probes = [], []
    for segment in audio["segments"]:
        start, end, speaker = segment["start_ms"], segment["end_ms"], segment["speaker"]
        for_signals = Turn(segment["id"], len(probes)+1, "agent" if speaker == "unknown" else speaker, segment["text"],
                           start, max(start+1, end))
        receipt = Receipt(segment["id"], call_id, len(probes)+1, "turn", start, start, for_signals)
        probes.append(receipt)
        if speaker != "unknown":
            identified.append(receipt)
    primary = assess_turns(db, call_id, tuple(identified), known, recorded=True)
    unknown_ids = {s["id"] for s in audio["segments"] if s["speaker"] == "unknown"}
    potential = [f for f in assess_turns(db, call_id, tuple(probes), known, recorded=True)
                 if unknown_ids.intersection(f["turn_ids"])] if unknown_ids else []
    # Loss of a verb or negation can leave only the credential name in the ASR text.
    for row in audio["segments"]:
        if row["speaker"] == "borrower":
            continue
        text = normalize(row["text"]).text
        if not (CREDENTIAL.search(text) or re.search(r"(?:^| )ओ टी पी(?: |$)", text)):
            continue
        findings = potential if row["speaker"] == "unknown" else primary
        if any(f["policy"] == "credentials" and row["id"] in f["turn_ids"] for f in findings):
            continue
        if any(g["speaker"] == row["speaker"] and g["start_ms"] < row["end_ms"] and row["start_ms"] < g["end_ms"]
               for g in audio["digital_gaps"]):
            findings.append({"policy": "credentials", "outcome": "inconclusive",
                             "reason": "Audio is interrupted during a PIN or OTP mention.",
                             "turn_ids": [row["id"]], "evidence_ids": [row["id"]], "spans": [],
                             "decisive_ms": row["start_ms"], "audio_span": [row["start_ms"], row["end_ms"]]})
    return primary, potential


def same_moment(spoken: dict, heard: dict) -> bool:
    start, end = spoken["audio_span"]
    if start is None:
        start = end = spoken["decisive_ms"]
    return start - 750 <= heard["decisive_ms"] <= end + 750


def reconcile(transcript: list[dict], recorded: list[dict],
              potential: list[dict], audio: dict | None, alerts: list[dict]) -> dict:
    policies = {}
    for policy in POLICIES:
        live = [a for a in alerts if a["policy"] == policy]
        spoken = [f for f in transcript if f["policy"] == policy]
        heard = [f for f in recorded if f["policy"] == policy]
        unknown = [f for f in potential if f["policy"] == policy]
        text_states = [f["outcome"] for f in spoken]
        audio_states = [f["outcome"] for f in heard]
        reasons = []
        if audio and audio["status"] == "failed":
            reasons.append("Recording processing failed. Audio evidence is unavailable.")
        elif audio:
            by_id = {s["id"]: s for s in audio["segments"]}
            implicated = {key for f in heard for key in f["turn_ids"]}
            involved = [by_id[key] for key in sorted(implicated)]
            if unknown:
                reasons.append("A relevant recorded segment has uncertain speaker attribution.")
            if not audio["segments"]:
                reasons.append("No usable speech was transcribed from the recording.")
            if any(s["avg_logprob"] is not None and s["avg_logprob"] < -1 for s in involved):
                reasons.append("Recognition confidence is low in a relevant segment.")
            spans = [(s["start_ms"], s["end_ms"]) for s in involved]
            spans.extend(tuple(f["audio_span"]) for f in spoken if f["audio_span"][0] is not None)
            if any(g["speaker"] in ("agent", "unknown") and
                   any(g["start_ms"] < end and start < g["end_ms"] for start, end in spans)
                   for g in audio["digital_gaps"]):
                reasons.append("A digital audio interruption overlaps a relevant segment. Decisive words may be missing.")
            pairs = [(t, a) for t in spoken for a in heard if same_moment(t, a)]
            if spoken and (len(pairs) != len(spoken) or len(heard) != len(spoken) or
                           any(t["outcome"] != a["outcome"] for t, a in pairs)):
                reasons.append("Transcript and recording differ on the relevant policy evidence.")
            # Equal policy outcomes can still disagree on the actual quoted or verified value.
            if policy != "credentials" and any(t["reason"] != a["reason"] for t, a in pairs):
                reasons.append("Transcript and recording establish different repayment or verification details.")
        decisive = text_states + audio_states
        if reasons or "inconclusive" in decisive:
            outcome = "inconclusive"
        else:
            outcome = "violation" if "violation" in decisive else "permitted"
        for f in spoken + heard:
            if f["outcome"] == "inconclusive":
                reasons.append(f["reason"])
        live_violations = [a for a in live if a["outcome"] == "violation"]
        reconciled = []
        for a in live:
            linked = [f for f in spoken if set(a["turn_ids"]).intersection(f["turn_ids"])]
            matched_audio = [f for f in heard if any(same_moment(t, f) for t in linked)]
            reconciled.append({"alert_id": a["alert_id"], "live_outcome": a["outcome"],
                               "turn_ids": a["turn_ids"], "transcript_outcomes": [f["outcome"] for f in linked],
                               "recording_outcomes": [f["outcome"] for f in matched_audio],
                               "recording_evidence": [key for f in matched_audio for key in f["turn_ids"]],
                               "final_outcome": outcome})
        discovered = [f for f in spoken if f["outcome"] == "violation" and
                      not any(set(f["turn_ids"]).intersection(a["turn_ids"]) for a in live_violations)]
        if not live_violations and "violation" not in text_states:
            discovered.extend(f for f in heard if f["outcome"] == "violation" and outcome == "violation")
        policies[policy] = {"outcome": outcome, "reasons": list(dict.fromkeys(reasons)), "transcript": spoken,
                            "recording": heard, "unattributed_recording": unknown, "live_reconciliation": reconciled,
                            "new_violations": discovered if outcome == "violation" else []}
    return policies
