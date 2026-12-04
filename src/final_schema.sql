CREATE TABLE IF NOT EXISTS final_jobs (
    call_id TEXT PRIMARY KEY REFERENCES calls, completion_ms INTEGER NOT NULL,
    ready_ms INTEGER NOT NULL, requested INTEGER NOT NULL DEFAULT 1,
    published INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS recordings (
    call_id TEXT PRIMARY KEY REFERENCES calls, digest TEXT NOT NULL, source TEXT NOT NULL,
    channels TEXT NOT NULL, wav BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS recording_results (
    call_id TEXT PRIMARY KEY REFERENCES recordings, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS final_reports (
    call_id TEXT NOT NULL REFERENCES final_jobs, revision INTEGER NOT NULL,
    generation INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(call_id,revision)
);
CREATE TABLE IF NOT EXISTS final_case_policies (
    call_id TEXT NOT NULL REFERENCES review_cases, policy TEXT NOT NULL,
    first_revision INTEGER NOT NULL, PRIMARY KEY(call_id,policy),
    FOREIGN KEY(call_id,first_revision) REFERENCES final_reports(call_id,revision)
);
CREATE INDEX IF NOT EXISTS final_pending ON final_jobs(ready_ms) WHERE requested > published;
