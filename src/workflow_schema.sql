CREATE TABLE IF NOT EXISTS reviewer_assessments (
    call_id TEXT NOT NULL,
    policy TEXT NOT NULL,
    version INTEGER NOT NULL,
    report_revision INTEGER NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('permitted','violation','inconclusive')),
    note TEXT NOT NULL,
    saved_ms INTEGER NOT NULL,
    PRIMARY KEY(call_id,policy,version),
    FOREIGN KEY(call_id,policy) REFERENCES final_case_policies(call_id,policy),
    FOREIGN KEY(call_id,report_revision) REFERENCES final_reports(call_id,revision)
);
CREATE TABLE IF NOT EXISTS paired_runs (
    call_id TEXT PRIMARY KEY REFERENCES calls,
    replay_key TEXT NOT NULL
);
