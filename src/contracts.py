"""Version 1 wire contracts. Milliseconds are offsets from the call's UTC start."""

from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal
import re


def require_text(*values: str) -> None:
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError("Expected nonempty text")


def nonnegative(*values: int) -> None:
    if any(type(value) is not int or not 0 <= value <= 2**63 - 1 for value in values):
        raise ValueError("Expected nonnegative integer within SQLite range")


@dataclass(frozen=True)
class Call:
    call_id: str
    scenario: str
    language: str
    agent_release: str
    audit_version: str
    started_utc: str | None = None
    loan_id: str | None = None
    installment_id: str | None = None

    def __post_init__(self):
        require_text(self.call_id, self.scenario, self.agent_release, self.audit_version)
        if self.loan_id is not None or self.installment_id is not None:
            require_text(self.loan_id, self.installment_id)
        if self.language not in {"en", "hi", "mixed", "unknown"}:
            raise ValueError("Unknown language group")
        if self.started_utc is not None:
            instant = datetime.fromisoformat(self.started_utc)
            if instant.utcoffset() is None or instant.utcoffset().total_seconds() != 0:
                raise ValueError("Call start must be UTC")


@dataclass(frozen=True)
class Turn:
    turn_id: str
    sequence: int
    speaker: str
    text: str
    audio_start_ms: int | None = None
    audio_end_ms: int | None = None

    def __post_init__(self):
        require_text(self.turn_id, self.text)
        nonnegative(self.sequence)
        if self.sequence == 0 or self.speaker not in {"agent", "borrower"}:
            raise ValueError("Invalid turn sequence or speaker")
        if self.audio_start_ms is not None or self.audio_end_ms is not None:
            nonnegative(self.audio_start_ms, self.audio_end_ms)
            if self.audio_start_ms >= self.audio_end_ms:
                raise ValueError("Audio span must have positive duration")


@dataclass(frozen=True)
class Verification:
    successful: bool
    effective_ms: int
    source: str
    complete_history: bool

    def __post_init__(self):
        require_text(self.source)
        nonnegative(self.effective_ms)
        if type(self.successful) is not bool or type(self.complete_history) is not bool:
            raise ValueError("Verification result and history completeness must be boolean")


@dataclass(frozen=True)
class LoanFact:
    loan_id: str
    installment_id: str
    valid_from: str
    valid_until: str
    currency: str
    due_date: str
    scheduled: str
    paid: str
    balance: str
    source: str

    def __post_init__(self):
        require_text(self.loan_id, self.installment_id, self.source)
        dates = [date.fromisoformat(value) for value in (self.valid_from, self.valid_until, self.due_date)]
        if dates[0] >= dates[1] or any(d.isoformat() != s for d, s in
                                       zip(dates, (self.valid_from, self.valid_until, self.due_date))):
            raise ValueError("Expected ISO dates and a nonempty validity interval")
        if not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("Expected a three-letter currency code")
        for value in (self.scheduled, self.paid, self.balance):
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
                raise ValueError("Expected an exact nonnegative decimal string")

    def amount_for(self, quote_type: str) -> Decimal:
        if quote_type not in {"scheduled", "balance"}:
            raise ValueError("Expected scheduled or balance quote")
        return Decimal(self.scheduled if quote_type == "scheduled" else self.balance)


@dataclass(frozen=True)
class Observation:
    action: str
    request_id: str

    def __post_init__(self):
        require_text(self.action, self.request_id)


PAYLOADS = {"turn": Turn, "verification": Verification, "loan": LoanFact,
            "observation": Observation, "completed": type(None)}


@dataclass(frozen=True)
class Receipt:
    event_id: str
    call_id: str
    sequence: int
    kind: str
    occurred_ms: int
    received_ms: int
    payload: Turn | Verification | LoanFact | Observation | None

    def __post_init__(self):
        require_text(self.event_id, self.call_id)
        nonnegative(self.sequence, self.occurred_ms, self.received_ms)
        if self.sequence == 0 or self.received_ms < self.occurred_ms:
            raise ValueError("Receipt cannot precede occurrence or start at sequence zero")
        if self.kind not in PAYLOADS or type(self.payload) is not PAYLOADS[self.kind]:
            raise ValueError("Event kind disagrees with payload")
        if isinstance(self.payload, Verification) and self.payload.effective_ms > self.occurred_ms:
            raise ValueError("Verification record precedes its claimed result")

    def wire(self) -> dict:
        return {"version": 1, **asdict(self)}

    @classmethod
    def from_wire(cls, record: dict):
        fields = record.copy()
        version = fields.pop("version", None)
        if type(version) is not int or version != 1 or fields.get("kind") not in PAYLOADS:
            raise ValueError("Unknown event version or kind")
        try:
            body = fields["payload"]
            if body is not None:
                fields["payload"] = PAYLOADS[fields["kind"]](**body)
            return cls(**fields)
        except (KeyError, TypeError) as error:
            raise ValueError("Malformed event or payload fields") from error
