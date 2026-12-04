CREATE TABLE simulator_inputs (
    event_id TEXT PRIMARY KEY, call_id TEXT NOT NULL REFERENCES calls,
    position INTEGER NOT NULL, received_ms INTEGER NOT NULL, fingerprint TEXT NOT NULL,
    emitted INTEGER NOT NULL CHECK(emitted IN (0,1)),
    UNIQUE(call_id,position)
);
CREATE TABLE simulator_effects (
    command_id TEXT PRIMARY KEY REFERENCES commands,
    acknowledged INTEGER NOT NULL DEFAULT 0 CHECK(acknowledged IN (0,1))
);
CREATE TABLE handoff_events (
    event_id TEXT PRIMARY KEY REFERENCES receipts, command_id TEXT NOT NULL REFERENCES commands
);
CREATE INDEX handoff_command_trace ON handoff_events(command_id);
