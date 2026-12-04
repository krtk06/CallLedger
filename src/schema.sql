CREATE TABLE calls (
    call_id TEXT PRIMARY KEY, scenario TEXT NOT NULL, language TEXT NOT NULL,
    agent_release TEXT NOT NULL, audit_version TEXT NOT NULL, started_utc TEXT
);
CREATE TABLE receipts (
    event_id TEXT PRIMARY KEY, call_id TEXT NOT NULL REFERENCES calls,
    sequence INTEGER NOT NULL, kind TEXT NOT NULL,
    occurred_ms INTEGER NOT NULL, received_ms INTEGER NOT NULL,
    turn_id TEXT, turn_sequence INTEGER, body TEXT NOT NULL,
    UNIQUE(call_id, sequence), UNIQUE(call_id, turn_id)
);
