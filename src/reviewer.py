"""Read-only, loopback reviewer for completed transcript reports."""

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from html import escape
from pathlib import Path
import json
import re
from socketserver import ThreadingMixIn
import sqlite3
from threading import Lock
from urllib.parse import parse_qs, quote
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from .final_review import Report, report_for
from .live import RULE_VERSION, live_feed
from .live_view import fragment, live_page
from .handoff_view import navigation
from .final_queue import final_document, playback_mix
from .final_view import render_final
from .case_review import case_context, review_queue
from .case_routes import submit_assessment
from .workflow_view import NAV, case_page, queue_page, workspace_page
from .release_view import comparison_page, trends_page

LIVE_SEQUENCE = """SELECT max(sequence) FROM receipts JOIN calls USING(call_id)
                   WHERE call_id=? AND audit_version=?"""

STYLE = """
:root { color-scheme: light; font: 100%/1.55 'Inter', 'Segoe UI', sans-serif;
  color: #192b33; background: #f4f6f5; }
* { box-sizing: border-box; }
body { margin: 0; }
header { background: #183a37; color: white; padding: .85rem max(5vw, calc((100vw - 54rem)/2)); }
header strong { font-size: 1.25rem; margin-right: 1.1rem; }
header nav { display:flex; flex-wrap:wrap; gap:.4rem 1.2rem; margin-top:.45rem; }
header nav a { color:#e0f2ec; }
main { width: min(90%, 54rem); margin: 3rem auto; }
h1 { font-size: clamp(2rem, 6vw, 3rem); line-height: 1.1; margin: 0; }
h2 { font-size: 1.25rem; margin: 1.6rem 0 .3rem; }
dl { display: flex; flex-wrap: wrap; gap: 1rem 3rem; margin: 1.6rem 0; }
dt, .time { color: #4a5e64; font-size: .875rem; }
dd { margin: 0; font-weight: 600; overflow-wrap: anywhere; }
ol { list-style: none; padding: 0; border: 1px solid #cad5d2; border-radius: .7rem;
  background: white; overflow: hidden; }
li { display: grid; grid-template-columns: 5rem 6rem 1fr; gap: 1rem; padding: 1rem 1.3rem; }
li + li { border-top: 1px solid #dce4e2; }
.time { font-variant-numeric: tabular-nums; }
.speech { overflow-wrap: anywhere; white-space: pre-wrap; }
.handoff-trace li { grid-template-columns: 5rem 1fr; }
nav ul { display: flex; flex-wrap: wrap; gap: .65rem 1rem; padding: 0; }
nav li { display: block; border: none; padding: 0; }
nav a { color: #17544d; }
@media (max-width: 35rem) { main { margin-top: 2rem; } li { grid-template-columns: 4rem 1fr; gap: .3rem; }
  .speech { grid-column: 1 / -1; } }
"""


def render(report: Report, examples=()) -> bytes:
    turns = "".join(
        f'<li><span class="time">{turn.at_ms / 1000:.3f} s</span>'
        f'<strong>{escape(turn.speaker.title())}</strong>'
        f'<span class="speech">{escape(turn.text)}</span></li>'
        for turn in report.turns
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<link rel="icon" href="data:,"><title>Call report · CallLedger</title><style>{STYLE}</style></head>
<body><header><strong>CallLedger</strong>{NAV}</header><main><h1>Call report</h1>
<dl><div><dt>Call ID</dt><dd>{escape(report.call_id)}</dd></div>
<div><dt>Call status</dt><dd>Completed</dd></div>
<div><dt>Duration</dt><dd>{report.duration_ms / 1000:.3f} s</dd></div>
<div><dt>Policy assessment</dt><dd>Unevaluated</dd></div></dl>
<p><a href="/final/{quote(report.call_id, safe="")}">Final review</a></p>
<h2>Transcript</h2><ol>{turns}</ol>{navigation(examples)}</main></body></html>""".encode("utf-8")


def respond(path: Path, default_id: str, environ, start_response, *, examples=(), sample_links=(), poll_version=None):
    route = environ["PATH_INFO"]
    headers = []
    content_type = "text/html; charset=utf-8"
    if environ["REQUEST_METHOD"] == "POST" and route.startswith("/case/") and route.endswith("/assessment"):
        call_id = route.removeprefix("/case/").removesuffix("/assessment")
        status, body, headers = submit_assessment(path, call_id, environ, STYLE)
    elif environ["REQUEST_METHOD"] != "GET":
        status, body = "405 Method Not Allowed", b"Use GET"
        headers.append(("Allow", "GET"))
    elif route == "/":
        status, body = "302 Found", b""
        if default_id:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                row = db.execute("SELECT audit_version FROM calls WHERE call_id=?", (default_id,)).fetchone()
            section = "/live/" if row == (RULE_VERSION,) else "/reports/"
            headers.append(("Location", section + quote(default_id, safe="")))
        else:
            headers.append(("Location", "/queue"))
    elif route in {"/queue", "/compare", "/trends"}:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            status = "200 OK"
            if route == "/queue":
                pending, = db.execute("SELECT count(*) FROM final_jobs WHERE requested>published").fetchone()
                body = queue_page(review_queue(db), STYLE, pending, sample_links)
            else:
                query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
                params = {name: values[0] for name, values in query.items()}
                renderer = comparison_page if route == "/compare" else trends_page
                try:
                    body = renderer(db, params, STYLE)
                except ValueError as error:
                    status, body = "400 Bad Request", workspace_page("Invalid filters", f"<p>{escape(str(error))}</p>", STYLE)
    elif route.startswith(("/final/", "/api/final/", "/case/", "/recordings/")):
        status, body, content_type = final_response(path, route, environ.get("QUERY_STRING", ""))
        if status == "200 OK" and content_type == "audio/wav":
            status, body, headers = recording_range(body, environ.get("HTTP_RANGE", ""))
    elif route.startswith(("/api/live/", "/live/")):
        api = route.startswith("/api/live/")
        html_poll = api and environ.get("HTTP_ACCEPT") == "text/html"
        call_id = route.removeprefix("/api/live/" if api else "/live/")
        client_tag = environ.get("HTTP_IF_NONE_MATCH")
        if html_poll and client_tag and poll_version is not None and poll_version(call_id) == client_tag:
            start_response("304 Not Modified", [("ETag", client_tag), ("Content-Length", "0")])
            return [b""]
        unchanged = False
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            if html_poll:
                row = db.execute(LIVE_SEQUENCE, (call_id, RULE_VERSION)).fetchone()
                if row[0] is not None:
                    etag = f'"{RULE_VERSION}-{row[0]}"'
                    headers.append(("ETag", etag))
                    # The HTML fragment changes through delivered receipts and their atomic decisions.
                    unchanged = environ.get("HTTP_IF_NONE_MATCH") == etag
            feed = None if unchanged else live_feed(db, call_id)
        status, body = "404 Not Found", b"Unknown live call"
        if unchanged:
            status, body = "304 Not Modified", b""
        elif feed is not None:
            status = "200 OK"
            if not api:
                body = live_page(feed, STYLE, examples)
            elif html_poll:
                body = fragment(feed).encode("utf-8")
            else:
                content_type = "application/json; charset=utf-8"
                body = json.dumps(feed, ensure_ascii=False).encode("utf-8")
    else:
        report = None
        live_report = False
        if route.startswith("/reports/"):
            call_id = route.removeprefix("/reports/")
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                live_report = db.execute("SELECT audit_version FROM calls WHERE call_id=?", (call_id,)).fetchone() == (RULE_VERSION,)
                if not live_report:
                    report = report_for(db, call_id)
        if live_report:
            status, body = "302 Found", b""
            headers.append(("Location", "/live/" + quote(call_id, safe="")))
        else:
            status, body = ("200 OK", render(report, examples)) if report else ("404 Not Found", b"Report unavailable")
    start_response(status, [*headers, ("Content-Type", content_type),
                            ("Content-Length", str(len(body))), ("Cache-Control", "no-store")])
    return [body]


def recording_range(data: bytes, requested: str):
    headers = [("Accept-Ranges", "bytes")]
    if not requested:
        return "200 OK", data, headers
    match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", requested)
    size = len(data)
    if match and any(match.groups()):
        first, last = match.groups()
        if first:
            start = int(first)
            end = min(int(last), size - 1) if last else size - 1
        else:
            start, end = max(0, size - int(last)), size - 1
        if start <= end:
            headers.append(("Content-Range", f"bytes {start}-{end}/{size}"))
            return "206 Partial Content", data[start:end+1], headers
    headers.append(("Content-Range", f"bytes */{size}"))
    return "416 Range Not Satisfiable", b"", headers


def final_response(path: Path, route: str, query: str):
    prefix, _, call_id = route.removeprefix("/").removeprefix("api/").partition("/")
    content_type = "text/html; charset=utf-8"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if prefix == "recordings":
            row = db.execute("SELECT wav FROM recordings WHERE call_id=?", (call_id,)).fetchone()
            if row is None:
                return "404 Not Found", b"Recording unavailable", content_type
            data = playback_mix(row[0]) if parse_qs(query).get("mix") == ["mono"] else row[0]
            return "200 OK", data, "audio/wav"
        if prefix == "case" and not db.execute("SELECT 1 FROM review_cases WHERE call_id=?", (call_id,)).fetchone():
            return "404 Not Found", b"Case unavailable", content_type
        parameters = parse_qs(query, keep_blank_values=True)
        if prefix == "case" and "revision" not in parameters:
            context = case_context(db, call_id, parameters.get("policy", [None])[0])
            if context:
                message = "Assessment saved." if parameters.get("saved") == ["1"] else ""
                return "200 OK", case_page(context, STYLE, message), content_type
            if "policy" in parameters:
                return "404 Not Found", b"Case finding unavailable", content_type
        try:
            requested = parameters.get("revision")
            revision = int(requested[0]) if requested is not None else None
            if revision is not None and not 1 <= revision <= 2**63-1:
                raise ValueError
        except ValueError:
            return "400 Bad Request", b"Invalid report revision", content_type
        report = final_document(db, call_id, revision)
    if report is None:
        return "404 Not Found", b"Final report unavailable", content_type
    if route.startswith("/api/"):
        return "200 OK", json.dumps(report, ensure_ascii=False).encode(), "application/json; charset=utf-8"
    return "200 OK", render_final(report, STYLE), content_type


class ReviewerRequestHandler(WSGIRequestHandler):
    def handle(self) -> None:
        try:
            super().handle()
        except TimeoutError:
            # Browsers may open a speculative connection and never send a request.
            return


class ReviewerServer(ThreadingMixIn, WSGIServer):
    """An idle browser preconnection must not block requests from another tab."""

    daemon_threads = True
    live_reader = None
    request_pool = None
    request_queue_size = 64

    def process_request(self, request, client_address) -> None:
        if self.request_pool is None:
            super().process_request(request, client_address)
            return
        # A preconnected tab can leave a socket idle without holding a worker indefinitely.
        request.settimeout(5)
        self.request_pool.submit(self.process_request_thread, request, client_address)

    def poll_version(self, call_id: str) -> str | None:
        with self.live_reader_lock:
            if self.live_reader is None:
                return None
            sequence, = self.live_reader.execute(LIVE_SEQUENCE, (call_id, RULE_VERSION)).fetchone()
        return f'"{RULE_VERSION}-{sequence}"' if sequence is not None else None

    def server_close(self) -> None:
        super().server_close()
        if self.request_pool is not None:
            self.request_pool.shutdown()
            self.request_pool = None
        if self.live_reader is not None:
            with self.live_reader_lock:
                self.live_reader.close()
                self.live_reader = None


def server(path: Path, default_id: str, port: int, examples=(), handler=ReviewerRequestHandler, *, sample_links=()):
    http = make_server("127.0.0.1", port, None, ReviewerServer, handler)
    try:
        http.live_reader_lock = Lock()
        http.live_reader = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        http.request_pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="reviewer")
        http.set_app(partial(respond, path, default_id, examples=examples, sample_links=sample_links,
                             poll_version=http.poll_version))
    except BaseException:
        http.server_close()
        raise
    return http
