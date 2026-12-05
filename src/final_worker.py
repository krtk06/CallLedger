"""Process due reviews outside ingestion and publish each revision transactionally."""

from contextlib import contextmanager, nullcontext
import json
import logging
from pathlib import Path
import sqlite3
from threading import Event, Thread

from .call_control import handoff_record
from .final_assessment import assess_turns, reconcile, recorded_findings
from .final_queue import EVIDENCE_WAIT_MS, wall_ms
from .journaling import timeline, write_transaction
from .live import live_feed
from .recording import transcribe_recording
from .storage import journal

LOG = logging.getLogger(__name__)


def recording_result(db, call_id: str, model_dir: Path | None) -> dict | None:
    row = db.execute("SELECT digest,source,channels,wav FROM recordings WHERE call_id=?", (call_id,)).fetchone()
    if row is None:
        return None
    saved = db.execute("SELECT body FROM recording_results WHERE call_id=?", (call_id,)).fetchone()
    if saved is not None:
        return json.loads(saved[0])
    digest, source, channels, wav = row
    language, = db.execute("SELECT language FROM calls WHERE call_id=?", (call_id,)).fetchone()
    try:
        result = transcribe_recording(wav, json.loads(channels), language, model_dir)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        result = {"status": "failed", "error": f"{type(error).__name__}: {error}"}
    result.update(digest=digest, source=source)
    with write_transaction(db):
        db.execute("INSERT INTO recording_results VALUES (?,?) ON CONFLICT DO NOTHING",
                   (call_id, json.dumps(result, ensure_ascii=False)))
        saved = db.execute("SELECT body FROM recording_results WHERE call_id=?", (call_id,)).fetchone()
    return json.loads(saved[0])


def review_snapshot(db, key: str, audio: dict | None):
    with (nullcontext() if db.in_transaction else db):
        if not db.in_transaction:
            db.execute("BEGIN")
        job = db.execute("SELECT requested,published,completion_ms,ready_ms FROM final_jobs WHERE call_id=?",
                         (key,)).fetchone()
        if job[0] == job[1]:
            return None
        recording = db.execute("""SELECT r.digest,a.body FROM recordings r
                                  LEFT JOIN recording_results a USING(call_id) WHERE r.call_id=?""",
                               (key,)).fetchone()
        # The recognition cache can change while a previous inference is in flight.
        if recording and (audio is None or recording[1] is None or json.loads(recording[1]) != audio):
            return None
        known = timeline(db, key)
        turns = tuple(e for e in known if e.kind == "turn")
        transcript = assess_turns(db, key, turns, known)
        recorded, potential = (recorded_findings(db, key, known, audio)
                               if audio and audio["status"] == "transcribed" else ([], []))
        feed = live_feed(db, key)
        handoff = feed["handoff"] if feed else handoff_record(db, key)
    alerts = feed["alerts"] if feed else []
    report = {"call_id": key, "status": "complete", "through_sequence": known[-1].sequence,
              "turns": [e.wire() for e in turns], "receipts": [e.wire() for e in known if e.kind != "turn"],
              "policies": reconcile(transcript, recorded, potential, audio, alerts),
              "live_alerts": alerts, "handoff": handoff, "audio": audio}
    return job, recording, report


def review_due(db, model_dir: Path | None, *, call_id: str | None = None, now: int | None = None,
               recorded: bool | None = None, stop: Event | None = None) -> int:
    eligible = wall_ms() if now is None else now
    jobs = db.execute("""SELECT j.call_id FROM final_jobs j LEFT JOIN recordings r USING(call_id)
                         WHERE ready_ms<=? AND requested>published AND (? IS NULL OR j.call_id=?)
                           AND (? IS NULL OR (r.call_id IS NOT NULL)=?)
                         ORDER BY ready_ms,j.call_id""", (eligible, call_id, call_id, recorded, recorded)).fetchall()
    published = 0
    for key, in jobs:
        if stop is not None and stop.is_set():
            break
        audio = recording_result(db, key, model_dir) if recorded is not False else None
        snapshot = review_snapshot(db, key, audio)
        if snapshot is None:
            continue
        job, recording, report = snapshot
        requested, _, completed, ready = job
        uncertain = [name for name, outcome in report["policies"].items() if outcome["outcome"] == "inconclusive"]
        with write_transaction(db):
            current = db.execute("""SELECT requested,published,completion_ms,ready_ms FROM final_jobs
                                    WHERE call_id=?""", (key,)).fetchone()
            if current != job:
                continue
            latest, = db.execute("SELECT max(sequence) FROM receipts WHERE call_id=?", (key,)).fetchone()
            current_recording = db.execute("""SELECT r.digest,a.body FROM recordings r
                                              LEFT JOIN recording_results a USING(call_id) WHERE r.call_id=?""",
                                           (key,)).fetchone()
            if latest != report["through_sequence"] or current_recording != recording:
                continue
            revision, = db.execute("SELECT COALESCE(MAX(revision),0)+1 FROM final_reports WHERE call_id=?", (key,)).fetchone()
            ended = wall_ms()
            report.update(revision=revision, previous_revision=revision-1 if revision > 1 else None,
                          published_at_ms=ended, timing={"completion_received_at_ms": completed or None,
                                                       "available_after_ms": max(0, ended-completed) if completed else None,
                                                       "configured_evidence_wait_ms": EVIDENCE_WAIT_MS if ready else None})
            exists = db.execute("SELECT 1 FROM review_cases WHERE call_id=?", (key,)).fetchone()
            report["case_id"] = key if uncertain or exists else None
            db.execute("INSERT INTO final_reports VALUES (?,?,?,?)",
                       (key, revision, requested, json.dumps(report, ensure_ascii=False)))
            if uncertain:
                db.execute("INSERT INTO review_cases VALUES (?) ON CONFLICT DO NOTHING", (key,))
                db.executemany("INSERT INTO final_case_policies VALUES (?,?,?) ON CONFLICT DO NOTHING",
                               [(key, policy, revision) for policy in uncertain])
            db.execute("UPDATE final_jobs SET published=? WHERE call_id=?", (requested, key))
            published += 1
    return published


def retry_recording(db, call_id: str, *, allow_success: bool = False) -> bool:
    with write_transaction(db):
        row = db.execute("SELECT body FROM recording_results WHERE call_id=?", (call_id,)).fetchone()
        if not row or (not allow_success and json.loads(row[0])["status"] != "failed"):
            return False
        db.execute("DELETE FROM recording_results WHERE call_id=?", (call_id,))
        db.execute("UPDATE final_jobs SET requested=requested+1 WHERE call_id=?", (call_id,))
    return True


def worker_loop(path: Path, model_dir: Path | None, stop: Event, recorded: bool | None = None,
                write_timings: list[tuple[float, float]] | None = None) -> None:
    with journal(path, write_timings=write_timings) as db:
        while not stop.is_set():
            try:
                review_due(db, model_dir, recorded=recorded, stop=stop)
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
                LOG.exception("Final review worker could not publish: %s", error)
            if stop.wait(.2):
                return


@contextmanager
def review_worker(path: Path, model_dir: Path | None, *, write_timings: dict | None = None):
    stop = Event()
    # Recognition can block on CPU for many seconds. Transcript reviews use an independent lane.
    threads = [Thread(target=worker_loop, args=(path, model_dir, stop, recorded, timings), daemon=True)
               for recorded, timings in (
                   (False, None if write_timings is None else write_timings["transcript"]),
                   (True, None if write_timings is None else write_timings["recording"]),
               )]
    for thread in threads:
        thread.start()
    try:
        yield
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=1)
