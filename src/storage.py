"""One SQLite event journal. A completed journal is the durable report source."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .simulation import Event


@contextmanager
def journal(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                call_id TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                kind TEXT NOT NULL,
                at_ms INTEGER NOT NULL,
                speaker TEXT NOT NULL,
                text TEXT NOT NULL,
                PRIMARY KEY (call_id, sequence)
            )
        """)
        yield db


def history(db: sqlite3.Connection, call_id: str) -> tuple[Event, ...]:
    rows = db.execute("""
        SELECT kind, at_ms, speaker, text FROM events
        WHERE call_id = ? ORDER BY sequence
    """, (call_id,))
    return tuple(Event(*row) for row in rows)
