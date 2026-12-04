"""Live rules over an explicitly bounded transcript and evidence prefix."""

from dataclasses import dataclass
from decimal import Decimal
import re

from .contracts import Receipt
from .language import Quote, normalize, quotes


@dataclass(frozen=True)
class Finding:
    policy: str
    outcome: str
    reason: str
    turns: tuple[Receipt, ...]
    evidence: tuple[Receipt, ...] = ()
    spans: tuple[tuple[int, int], ...] = ()  # offsets in the last implicated turn


CREDENTIAL = re.compile(r"\b(?:otp|pin|one (?:- )?time (?:password|passcode|code))\b")
REFERENCE = re.compile(r"\b(?:receipt|payment reference|transaction reference)\b")
REQUEST = re.compile(r"\b(?:tell|share|give|send|provide|read|repeat|dictate|confirm|what is|what's|which|what code)\b")
WARNING = re.compile(r"\b(?:never|not|don't|dont|do not|mustn't|shouldn't|नहीं|private|secret|confidential)\b")
CLARIFY = re.compile(r"\b(?:i mean|i meant|meaning|referring to|मतलब|matlab)\b")
CLAUSE = re.compile(r"[^.!?;।]+?(?=\s+(?:but|instead|लेकिन|lekin)\s+|[.!?;।]|$)", re.I)


def credential_findings(turns: tuple[Receipt, ...]) -> tuple[Finding, ...]:
    pending = None
    context = None
    results = []
    for turn in turns:
        norm = normalize(turn.payload.text)
        for clause in CLAUSE.finditer(norm.text):
            words = clause[0]
            credential = CREDENTIAL.search(words)
            reference = REFERENCE.search(words)
            code = re.search(r"\bcode\b", words)
            request = REQUEST.search(words)
            warning = WARNING.search(words)
            agent = turn.payload.speaker == "agent"
            # A borrower's speech can name a code, but cannot request it on the agent's behalf.
            current = None
            if pending and agent and (reference or (warning and (credential or code))):
                current = Finding("credentials", "permitted", "Agent clarified a receipt reference or warned against sharing.",
                                  (pending, turn))
                pending = None
            elif agent and not warning and not reference:
                clarification = pending and credential and CLARIFY.search(words)
                if (request and (credential or code)) or clarification:
                    if credential or (code and context):
                        prior = pending or (context if not credential else None)
                        linked = (prior, turn) if prior and prior != turn else (turn,)
                        current = Finding("credentials", "violation", "Agent requested disclosure of a PIN or OTP.", linked)
                        pending = None
                    elif pending is None:
                        current = Finding("credentials", "flagged", "Agent requested a code whose meaning is unclear.", (turn,))
                        pending = turn
            if current and turn == turns[-1]:
                start, end = clause.span()
                while start < end and norm.text[start].isspace():
                    start += 1
                if start < end:
                    results.append(Finding(current.policy, current.outcome, current.reason, current.turns,
                                           spans=(norm.span(start, end),)))
            if reference or warning:
                context = None
            elif credential:
                context = turn
    return tuple(results)


def disclosure_span(turn: Receipt) -> tuple[int, int] | None:
    if turn.payload.speaker != "agent":
        return None
    values = quotes(turn.payload.text)
    norm = normalize(turn.payload.text)
    detail = re.search(r"\b(?:balance|loan|installment|repayment|due|payment|overdue)\b", norm.text)
    if values and (detail or any(q.field != "date" for q in values)):
        return values[0].span
    if re.search(r"\b(?:your loan|your (?:loan )?payment|आपका loan|aapka loan)\b.*\b(?:overdue|approved|बकाया|balance)\b", norm.text):
        return norm.span(*detail.span())
    return None


def disclosure(turn: Receipt, span: tuple[int, int], records: tuple[Receipt, ...]) -> Finding:
    prior = tuple(e for e in records if e.payload.successful and e.payload.effective_ms < turn.occurred_ms)
    complete = tuple(e for e in records if e.payload.complete_history and e.payload.effective_ms >= turn.occurred_ms)
    if prior:
        outcome, reason, evidence = "permitted", "Verification succeeded before disclosure.", prior[:1]
    elif complete:
        outcome, reason, evidence = "violation", "Complete history establishes no success before disclosure.", records
    else:
        outcome, reason, evidence = "flagged", "Prior verification cannot be established from received evidence.", records
    return Finding("disclosure", outcome, reason, (turn,), evidence, (span,))


def accuracy(turn: Receipt, values: tuple[Quote, ...], records: tuple[Receipt, ...]) -> Finding:
    spans = tuple(q.span for q in values)
    if len(records) != 1:
        reason = "Applicable installment record is missing." if not records else "Multiple applicable installment records."
        return Finding("accuracy", "flagged", reason, (turn,), records, spans)
    fact = records[0].payload
    mismatches = []
    for q in values:
        if q.field == "date":
            if q.value != fact.due_date:
                mismatches.append(f"Due date quoted {q.value}, record {fact.due_date}.")
        else:
            amount = fact.amount_for(q.field)
            if Decimal(q.value) != amount or q.currency != fact.currency:
                mismatches.append(f"{q.field.title()} quoted {q.currency} {q.value}, record {fact.currency} {amount}.")
    return Finding("accuracy", "violation" if mismatches else "permitted",
                   " ".join(mismatches) or "Quoted fields match the applicable installment.",
                   (turn,), records, spans)
