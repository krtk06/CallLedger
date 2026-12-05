"""Open or atomically upgrade the local SQLite journal."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock
from weakref import WeakValueDictionary

from .journaling import JournalConnection, WriteGate, append, legacy_call, legacy_receipt, register, timeline
from .simulation import Event

_gates = WeakValueDictionary()
_gate_registry_lock = Lock()


@contextmanager
def journal(path: Path, *, write_timings: list[tuple[float, float]] | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path = path.resolve()
    with _gate_registry_lock:
        gate = _gates.get(path)
        if gate is None:
            gate = WriteGate()
            _gates[path] = gate
    with closing(sqlite3.connect(path, factory=JournalConnection)) as db:
        db.write_gate = gate
        db.write_timings = write_timings
        db.execute("PRAGMA foreign_keys=ON")
        with gate.hold(), db:
            if db.execute("PRAGMA user_version").fetchone() == (0,):
                db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            version, = db.execute("PRAGMA user_version").fetchone()
            if version > 7:
                raise ValueError("Unsupported journal version")
            if version == 0:
                for statement in Path(__file__).with_name("schema.sql").read_text().split(";"):
                    if statement.strip():
                        db.execute(statement)
            if version < 3:
                db.execute("ALTER TABLE calls ADD COLUMN loan_id TEXT")
                db.execute("ALTER TABLE calls ADD COLUMN installment_id TEXT")
            if version == 0:
                legacy = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'").fetchone()
                if legacy:
                    for row in db.execute("""SELECT call_id,sequence,kind,at_ms,speaker,text
                                             FROM events ORDER BY call_id,sequence"""):
                        register(db, legacy_call(row[0]))
                        append(db, legacy_receipt(*row))
            if version < 2:
                for statement in Path(__file__).with_name("audit_schema.sql").read_text().split(";"):
                    if statement.strip():
                        db.execute(statement)
            if version < 4:
                db.execute("""CREATE TABLE live_findings (
                    decision_id TEXT PRIMARY KEY REFERENCES decisions,
                    cause_event TEXT NOT NULL REFERENCES receipts, spans TEXT NOT NULL)""")
                db.execute("CREATE INDEX decisions_feed ON decisions(call_id, through_sequence)")
            if version < 5:
                for statement in Path(__file__).with_name("handoff_schema.sql").read_text().split(";"):
                    if statement.strip():
                        db.execute(statement)
            if version < 6:
                for statement in Path(__file__).with_name("final_schema.sql").read_text().split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute("""INSERT INTO final_jobs(call_id,completion_ms,ready_ms)
                              SELECT call_id,0,0 FROM receipts WHERE kind='completed' ON CONFLICT DO NOTHING""")
            if version < 7:
                for statement in Path(__file__).with_name("workflow_schema.sql").read_text().split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute("PRAGMA user_version=7")
        yield db


def history(db: sqlite3.Connection, call_id: str) -> tuple[Event, ...]:
    """Phase 0 transcript projection for report readers."""
    events = []
    for receipt in timeline(db, call_id):
        if receipt.kind == "turn":
            events.append(Event("turn", receipt.occurred_ms, receipt.payload.speaker, receipt.payload.text))
        elif receipt.kind == "completed":
            events.append(Event("completed", receipt.occurred_ms))
    return tuple(events)
