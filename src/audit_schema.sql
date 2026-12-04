CREATE TABLE decisions (
    decision_id TEXT PRIMARY KEY, call_id TEXT NOT NULL REFERENCES calls, policy TEXT NOT NULL,
    outcome TEXT NOT NULL, reason TEXT NOT NULL, turn_ids TEXT NOT NULL, evidence_ids TEXT NOT NULL,
    decision_ms INTEGER NOT NULL, through_sequence INTEGER NOT NULL,
    previous_id TEXT UNIQUE REFERENCES decisions(decision_id),
    finding_id TEXT NOT NULL REFERENCES decisions(decision_id),
    FOREIGN KEY(call_id,through_sequence) REFERENCES receipts(call_id,sequence)
);
CREATE INDEX decision_history ON decisions(call_id,finding_id);
CREATE TABLE commands (
    command_id TEXT PRIMARY KEY, call_id TEXT NOT NULL REFERENCES calls,
    decision_id TEXT NOT NULL REFERENCES decisions, kind TEXT NOT NULL,
    acceptance_id TEXT REFERENCES receipts(event_id), request_id TEXT
);
CREATE UNIQUE INDEX one_transfer ON commands(call_id) WHERE kind='transfer';
CREATE UNIQUE INDEX one_callback ON commands(call_id,request_id) WHERE kind='callback';
CREATE TABLE review_cases (call_id TEXT PRIMARY KEY REFERENCES calls);
CREATE TABLE case_findings (
    call_id TEXT NOT NULL REFERENCES review_cases, finding_id TEXT NOT NULL REFERENCES decisions,
    PRIMARY KEY(call_id,finding_id)
);
