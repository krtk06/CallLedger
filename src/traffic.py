"""Exercise real receipt intake, CPU review, and the browser's HTTP polling contract."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from html import unescape
from http.client import HTTPConnection, HTTPException
import json
from multiprocessing import get_context
import os
from pathlib import Path
import platform
from queue import Empty, Queue
import re
import sqlite3
from threading import Event, Thread
from time import perf_counter, process_time
from wsgiref.simple_server import WSGIRequestHandler

from .final_queue import EVIDENCE_WAIT_MS, attach_recording
from .final_worker import review_worker
from .ingestion import accept
from .journaling import write_transaction
from .reviewer import server
from .simulator import deliver
from .storage import journal
from .traffic_inputs import traffic_inputs
from .traffic_summary import alert_metrics, distribution, interval_results, matched_reports, reconcile_alerts, recovery, report_metrics

POLL_SECONDS = .350
CLIENT_THREADS = 16
SUMMARY_POLL_SECONDS = .125
SAMPLE_SECONDS = 1
MAX_INTAKE_BATCH = 8
ALERT = re.compile(r'<article data-alert-id="([^"]*)" data-policy="([^"]*)"\s+data-outcome="([^"]*)" '
                   r'data-turn="([^"]*)"\s+data-trigger="([^"]*)">')
BACKLOG = """SELECT count(*), count(r.call_id), count(r.call_id)-count(a.call_id)
             FROM final_jobs j LEFT JOIN recordings r USING(call_id) LEFT JOIN recording_results a USING(call_id)
             WHERE requested>published"""
REPORTS = """SELECT r.rowid,r.call_id,COALESCE(json_extract(r.body,'$.audio.status'),'none')
             FROM final_reports r JOIN final_jobs j USING(call_id)
             WHERE r.rowid>? AND j.published=r.generation AND j.requested=j.published ORDER BY r.rowid"""


class QuietRequests(WSGIRequestHandler):
    def log_message(self, format, *args):
        pass


def serve_observer(path: Path, channel, stop) -> None:
    with channel, server(path, "", 0, handler=QuietRequests) as http:
        web = Thread(target=http.serve_forever, daemon=True)
        web.start()
        channel.send(http.server_port)
        stop.wait()
        http.shutdown()
        web.join()


@contextmanager
def reviewer_process(path: Path):
    # Load generators and the real reviewer share the machine, with separate Python interpreters.
    context = get_context("spawn")
    stop = context.Event()
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=serve_observer, args=(path, sender, stop))
    with receiver, sender:
        process.start()
        sender.close()
        try:
            if not receiver.poll(15):
                raise RuntimeError("Reviewer did not start")
            try:
                port = receiver.recv()
            except EOFError as error:
                raise RuntimeError("Reviewer stopped before opening its loopback port") from error
            yield port
        finally:
            stop.set()
            process.join(8)
            if process.is_alive():
                process.terminate()
                process.join()


def poll_live(port: int, call_id: str, origin: float, etag: str | None) -> tuple:
    started = perf_counter() - origin
    try:
        headers = {"Accept": "text/html"}
        if etag:
            headers["If-None-Match"] = etag
        with closing(HTTPConnection("127.0.0.1", port, timeout=2)) as http:
            http.request("GET", f"/api/live/{call_id}", headers=headers)
            with http.getresponse() as response:
                status = str(response.status)
                body = response.read()
                if status != "200":
                    return started, perf_counter()-origin, [], etag, status
                page = body.decode("utf-8")
                tag = response.getheader("ETag")
        found = []
        for match in ALERT.findall(page):
            alert_id, policy, outcome, turn, trigger = map(unescape, match)
            found.append((alert_id, (policy, outcome, turn, trigger.rsplit("/", 1)[-1])))
        return started, perf_counter()-origin, found, tag, "200"
    except (OSError, HTTPException, ValueError) as error:
        return started, perf_counter()-origin, [], etag, type(error).__name__


def offer(calls, clock, queue, updates, stop):
    planned = sorted((case.start + (receipt.received_ms/1000 if receipt else 0), case.replay.call.call_id,
                      receipt.sequence if receipt else 0, case, receipt)
                     for case in calls for receipt in (None, *case.replay.events))
    for due, _, _, case, receipt in planned:
        if stop.wait(max(0, due-clock())):
            return
        at = clock()
        updates.put(("offered", case, receipt, at, due))
        if receipt:
            queue.put((case, receipt))


def consume(path, clock, queue, updates, stop, write_timings):
    with journal(path, write_timings=write_timings) as db:
        pending = None
        while not stop.is_set():
            try:
                case, receipt = pending or queue.get(timeout=.05)
            except Empty:
                continue
            pending = None
            begun = clock()
            call = case.replay.call
            if call.scenario != "mixed-request" and not (receipt.kind == "completed" and case.recording):
                batch = [(case, receipt)]
                while len(batch) < MAX_INTAKE_BATCH:
                    try:
                        next_case, next_receipt = queue.get_nowait()
                    except Empty:
                        break
                    if next_case.replay.call.scenario == "mixed-request" or (
                            next_receipt.kind == "completed" and next_case.recording):
                        pending = next_case, next_receipt
                        break
                    batch.append((next_case, next_receipt))
                commit_batch(db, batch, clock, updates, begun)
                continue
            try:
                if receipt.kind == "completed" and case.recording:
                    attach_recording(db, call.call_id, Path(case.recording), ("agent", "borrower"))
                if call.scenario == "mixed-request":
                    delivered = deliver(db, call, receipt)
                else:
                    accept(db, call, receipt)
                    delivered = True
                updates.put(("done", case, receipt, clock(), (begun, delivered, None)))
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
                updates.put(("done", case, receipt, clock(), (begun, False, str(error))))


def commit_batch(db, batch, clock, updates, begun):
    if len(batch) == 1:
        case, receipt = batch[0]
        try:
            accept(db, case.replay.call, receipt)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            updates.put(("done", case, receipt, clock(), (begun, False, str(error))))
        else:
            updates.put(("done", case, receipt, clock(), (begun, True, None)))
        return
    outcomes = []
    try:
        with write_transaction(db):
            for case, receipt in batch:
                db.execute("SAVEPOINT receipt")
                failure = None
                try:
                    accept(db, case.replay.call, receipt)
                except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
                    db.execute("ROLLBACK TO receipt")
                    failure = str(error)
                db.execute("RELEASE receipt")
                outcomes.append(failure)
    except (OSError, sqlite3.Error) as error:
        outcomes = [str(error)] * len(batch)
    committed = clock()
    for (case, receipt), failure in zip(batch, outcomes, strict=True):
        updates.put(("done", case, receipt, committed, (begun, failure is None, failure)))


class TrafficRun:
    def __init__(self, calls, origin):
        self.calls = calls
        self.origin = origin
        self.arrivals = {}
        self.commits = {}
        self.seen = {}
        self.counters = Counter()
        self.errors = []
        self.intake_wait = []
        self.intake_service = []
        self.schedule_slip = []
        self.samples = []
        self.live = {}
        self.etags = {}
        self.final = {}
        self.cursor = 0
        self.call_rows = {
            case.replay.call.call_id: {
                "call_id": case.replay.call.call_id, "fixture": case.replay.call.scenario,
                "language": case.replay.call.language, "start_interval": case.interval,
                "pair": case.pair, "path": "recording" if case.recording else "transcript",
                "duration_ms": case.replay.events[-1].occurred_ms,
                "offered_s": None, "end_received_s": None, "end_committed_s": None, "turn_commits_s": [],
            } for case in calls
        }

    def seconds(self):
        return perf_counter()-self.origin

    def gather(self, updates):
        while True:
            try:
                kind, case, receipt, at, detail = updates.get_nowait()
            except Empty:
                break
            key = case.replay.call.call_id
            row = self.call_rows[key]
            if receipt is None:
                row["offered_s"] = at
                self.live[key] = (at, None)
                self.counters["offered"] += 1
                continue
            index = (key, receipt.event_id.rsplit("/", 1)[-1])
            if kind == "offered":
                self.counters["receipt_offered"] += 1
                self.arrivals[index] = at
                self.schedule_slip.append((at-detail)*1000)
                if receipt.kind == "completed":
                    row["end_received_s"] = at
                continue
            begun, delivered, error = detail
            self.commits[index] = at
            self.counters["receipt_processed"] += 1
            self.intake_wait.append((begun-self.arrivals[index])*1000)
            self.intake_service.append((at-begun)*1000)
            if error:
                self.errors.append({"call_id": key, "receipt": receipt.event_id, "error": error})
            if receipt.kind == "turn" and delivered:
                row["turn_commits_s"].append(at)
            if receipt.kind == "completed" and delivered:
                row["end_committed_s"] = at
                self.counters["completed"] += 1

    def poll(self, pool, port, now):
        for key, (eligible, task) in list(self.live.items()):
            if task is not None:
                if not task.done():
                    continue
                started, visible, found, tag, status = task.result()
                self.counters["http_polls"] += 1
                self.counters[f"http_{status}"] += 1
                if status in ("200", "304"):
                    self.etags[key] = tag
                for identifier, alert in found:
                    observed = self.seen.setdefault(key, {})
                    observed.setdefault(alert, (visible, identifier))
                    # Identical logical alerts with distinct durable IDs are extra deliveries.
                    if observed[alert][1] != identifier:
                        observed.setdefault((*alert[:3], f"{alert[3]}#duplicate:{identifier}"), (visible, identifier))
                completed = self.call_rows[key]["end_committed_s"]
                if status in ("200", "304") and completed is not None and started >= completed:
                    del self.live[key]
                    continue
                eligible = visible + POLL_SECONDS
                self.live[key] = (eligible, None)
            if now >= eligible:
                task = pool.submit(poll_live, port, key, self.origin, self.etags.get(key))
                self.live[key] = (eligible, task)

    def collect_final(self, reader):
        for sequence, key, status in reader.execute(REPORTS, (self.cursor,)).fetchall():
            self.cursor = sequence
            self.final.setdefault(key, (self.seconds(), status))

    def sample(self, reader, cpu_origin):
        pending, recorded, recognition = reader.execute(BACKLOG).fetchone()
        self.samples.append({"at_s": self.seconds(), "process_cpu_s": process_time()-cpu_origin,
                             "offered_calls": self.counters["offered"], "completed_calls": self.counters["completed"],
                             "active_calls": self.counters["offered"]-self.counters["completed"],
                             "live_backlog": self.counters["receipt_offered"]-self.counters["receipt_processed"],
                             "final_backlog": pending, "recording_backlog": recorded,
                             "recordings_awaiting_recognition": recognition,
                             "observer_pending_requests": sum(task is not None for _, task in self.live.values())})

    def result(self, intervals, horizon):
        rows = list(self.call_rows.values())
        for row in rows:
            visible, state = self.final.get(row["call_id"], (None, None))
            received = row["end_received_s"]
            row["visible_s"] = visible
            row["status"] = "unfinished" if visible is None else "failed" if state == "failed" else "ready"
            row["latency_ms"] = round((visible-received)*1000, 3) if visible is not None and received is not None else None
        alerts, extras = reconcile_alerts(self.calls, self.arrivals, self.seen)
        for alert in alerts:
            committed = self.commits.get((alert["call_id"], alert["trigger"]))
            if committed is not None and alert["latency_ms"] is not None:
                alert["receipt_to_commit_ms"] = round((committed - alert["receipt_s"]) * 1000, 3)
                alert["commit_to_observation_ms"] = round((alert["visible_s"] - committed) * 1000, 3)
        return {
            "alert_summary": alert_metrics(alerts, [a for a in alerts if a["latency_ms"] is not None], extras),
            "credential_stages": {outcome: alert_metrics(
                [a for a in alerts if a["policy"] == "credentials" and a["outcome"] == outcome],
                [a for a in alerts if a["policy"] == "credentials" and a["outcome"] == outcome and a["latency_ms"] is not None],
                [a for a in extras if a["policy"] == "credentials" and a["outcome"] == outcome])
                for outcome in ("flagged", "violation")},
            "intervals": interval_results(intervals, rows, alerts, extras, self.samples, horizon),
            "final_reports": {path: report_metrics([row for row in rows if row["path"] == path])
                              for path in ("transcript", "recording")},
            "matched_reports": matched_reports(rows),
            "mix": dict(Counter(row["language"] for row in rows)),
            "duration_ms": dict(Counter(row["duration_ms"] for row in rows)),
            "intake_queue_wait": distribution(self.intake_wait), "intake_service": distribution(self.intake_service),
            **{field: distribution([row[field] for row in alerts if field in row])
               for field in ("receipt_to_commit_ms", "commit_to_observation_ms")},
            "arrival_jitter": distribution(self.schedule_slip),
            "recovery": recovery(self.samples, intervals), "samples": self.samples,
            "observed_seconds": horizon, "http_and_intake": dict(self.counters),
            "errors": self.errors, "calls": rows, "expected_alerts": alerts, "extra_alerts": extras,
        }


def run_traffic(path: Path, model_dir: Path | None, intervals, seed: int, drain: float) -> dict:
    if not 0 < drain <= 600:
        raise ValueError("Drain window must be positive and at most 600 seconds")
    calls, hashes = traffic_inputs(intervals, seed)
    if not calls:
        raise ValueError("Expected at least one scheduled call")
    with journal(path) as db:
        if db.execute("SELECT 1 FROM calls LIMIT 1").fetchone():
            raise ValueError("Traffic benchmark requires a fresh journal")
        sqlite_mode, = db.execute("PRAGMA journal_mode").fetchone()
    write_timings = {lane: [] for lane in ("intake", "transcript", "recording")}
    with (reviewer_process(path) as port, review_worker(path, model_dir, write_timings=write_timings),
          closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as reader,
          ThreadPoolExecutor(max_workers=CLIENT_THREADS) as pollers):
        cpu_origin = process_time()
        run = TrafficRun(calls, perf_counter())
        stop = Event()
        queue, updates = Queue(), Queue()
        writer = Thread(target=consume, args=(path, run.seconds, queue, updates, stop, write_timings["intake"]), daemon=True)
        producer = Thread(target=offer, args=(calls, run.seconds, queue, updates, stop), daemon=True)
        writer.start()
        producer.start()
        next_sample = next_final = 0
        offering_seconds = sum(i[2] for i in intervals)
        last_offer = max(c.start + c.replay.events[-1].received_ms/1000 for c in calls)
        deadline = max(offering_seconds, last_offer) + drain
        try:
            while run.seconds() < deadline:
                now = run.seconds()
                run.gather(updates)
                run.poll(pollers, port, now)
                if now >= next_final:
                    run.collect_final(reader)
                    next_final = now + SUMMARY_POLL_SECONDS
                if now >= next_sample:
                    run.sample(reader, cpu_origin)
                    next_sample += SAMPLE_SECONDS
                if now >= offering_seconds and not producer.is_alive() and len(run.final) == len(calls) and not run.live:
                    break
                stop.wait(.015)
            horizon = run.seconds()
            run.gather(updates)
            run.sample(reader, cpu_origin)
            result = run.result(intervals, horizon)
        finally:
            stop.set()
            producer.join(timeout=1)
            writer.join(timeout=3)
    audio_info = reader_settings(path)
    return {"version": 1, "seed": seed, "manifest_sha256": hashes, "sqlite_mode": sqlite_mode,
            "review_workers": {"transcript": 1, "recording": 1}, "conditional_live_poll": True,
            "offering_seconds": offering_seconds, "last_completion_planned_s": last_offer,
            "max_intake_batch": MAX_INTAKE_BATCH,
            "reviewer_process": "separate",
            "max_drain_seconds": drain, "live_poll_ms": int(POLL_SECONDS*1000),
            "live_client_threads": CLIENT_THREADS, "final_observation_poll_ms": int(SUMMARY_POLL_SECONDS*1000),
            "evidence_wait_ms": EVIDENCE_WAIT_MS, "audio": next(iter(audio_info.values()), None),
            "audio_by_language": audio_info,
            "sqlite_writes": {lane: {"wait": distribution([wait for wait, _ in times]),
                                      "hold": distribution([hold for _, hold in times])}
                              for lane, times in write_timings.items()},
            "environment": {"platform": platform.platform(), "python": platform.python_version(),
                            "sqlite": sqlite3.sqlite_version, "logical_processors": os.cpu_count(),
                            "observed_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")},
            **result}


def reader_settings(path: Path) -> dict:
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("""SELECT c.language, r.body FROM recording_results r JOIN calls c USING(call_id)
                             WHERE json_extract(r.body,'$.status')='transcribed' ORDER BY r.rowid""")
        saved = {}
        for language, body in rows:
            if language not in saved:
                saved[language] = json.loads(body)["settings"]
    return saved
