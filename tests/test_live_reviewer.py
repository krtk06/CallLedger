import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from threading import Event, Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch
from wsgiref.simple_server import WSGIRequestHandler, make_server

from src.live_samples import conversation
from src.playback import run_live
from src.live_view import live_page
from src.final_worker import review_due
from src.review_demo import review_example
from src.reviewer import ReviewerRequestHandler, ReviewerServer, final_response, respond
from src.storage import journal


class ReviewerTests(unittest.TestCase):
    def test_idle_browser_timeout_closes_without_hiding_other_errors(self):
        handler = object.__new__(ReviewerRequestHandler)
        with patch.object(WSGIRequestHandler, "handle", side_effect=TimeoutError):
            handler.handle()
        with patch.object(WSGIRequestHandler, "handle", side_effect=RuntimeError("unexpected")):
            with self.assertRaisesRegex(RuntimeError, "unexpected"):
                handler.handle()

    def chromium(self):
        windows = [Path(os.environ.get(var, ".")) / suffix
                   for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
                   for suffix in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
        candidates = [os.environ.get("YUBI_CHROMIUM"), shutil.which("chromium"), shutil.which("google-chrome"),
                      *windows, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
        chrome = next((p for p in candidates if p and Path(p).is_file()), None)
        self.assertIsNotNone(chrome, "Set YUBI_CHROMIUM to a Chrome, Chromium or Edge executable")
        return str(chrome)

    def chromium_dom(self, application):
        with tempfile.TemporaryDirectory() as profile, make_server("127.0.0.1", 0, application) as http:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                result = subprocess.run([self.chromium(), "--headless", "--disable-gpu", "--no-first-run",
                                         "--disable-background-networking", "--disable-extensions",
                                         f"--user-data-dir={profile}", "--virtual-time-budget=2500", "--dump-dom",
                                         f"http://127.0.0.1:{http.server_port}/"], capture_output=True, timeout=30)
            finally:
                http.shutdown()
                thread.join()
        self.assertEqual(result.returncode, 0, result.stderr[-800:])
        return result.stdout

    def test_browser_refresh_recovers_and_displays_new_feed(self):
        polls = []
        initial = {"call_id": "browser", "completed": False, "receipts": [], "alerts": [], "commands": []}

        def application(env, start):
            if env["PATH_INFO"] == "/":
                start("200 OK", [("Content-Type", "text/html; charset=utf-8")])
                return [live_page(initial, "")]
            polls.append((env["PATH_INFO"], env["HTTP_ACCEPT"], env.get("HTTP_IF_NONE_MATCH")))
            if len(polls) == 1:
                start("503 Unavailable", [("Content-Type", "text/html")])
                return [b"Temporarily unavailable"]
            if env.get("HTTP_IF_NONE_MATCH") == '"version-1"':
                start("304 Not Modified", [("ETag", '"version-1"')])
                return [b""]
            start("200 OK", [("Content-Type", "text/html"), ("ETag", '"version-1"')])
            return [b"<article>New live decision</article>"]

        page = self.chromium_dom(application)
        self.assertEqual(polls[:2], [("/api/live/browser", "text/html", None)] * 2)
        self.assertIn(("/api/live/browser", "text/html", '"version-1"'), polls)
        self.assertIn(b'<article>New live decision</article>', page)
        self.assertIn(b'<p role="status" id="connection"></p>', page)

    def test_browser_seeks_to_disputed_recording_turn(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "review.db"
            with journal(path) as db:
                call_id = review_example(db, "dropout", 42)
                with patch("src.final_worker.transcribe_recording", side_effect=RuntimeError("disabled for browser test")):
                    review_due(db, Path(folder), now=10**14)

            complete = Event()
            observed = []

            def application(env, start):
                route = env["PATH_INFO"]
                if route == "/":
                    status, body, mime = final_response(path, "/case/"+call_id, "policy=credentials")
                    marker = b"""<script>
const sample = document.querySelector("audio");
sample.addEventListener("seeked", () => {
  fetch("/seek-result?at=" + sample.currentTime.toFixed(3));
});
</script>"""
                    body = body.replace(b"</body>", marker + b"</body>")
                elif route == "/seek-result":
                    observed.append(env["QUERY_STRING"])
                    complete.set()
                    status, body, mime = "200 OK", b"", "text/plain"
                else:
                    return respond(path, call_id, env, start)
                start(status, [("Content-Type", mime), ("Content-Length", str(len(body)))])
                return [body]

            with make_server("127.0.0.1", 0, application, ReviewerServer) as http:
                thread = Thread(target=http.serve_forever, daemon=True)
                thread.start()
                process = subprocess.Popen([self.chromium(), "--headless", "--disable-gpu", "--no-first-run",
                                            "--disable-background-networking", "--disable-extensions",
                                            f"--user-data-dir={Path(folder) / 'chrome'}",
                                            f"http://127.0.0.1:{http.server_port}/"],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    self.assertTrue(complete.wait(8), "Chrome did not report a completed seek")
                    self.assertIn("at=10.000", observed)
                finally:
                    process.terminate()
                    process.wait(timeout=5)
                    http.shutdown()
                    thread.join()

    def test_open_call_feed_until_completion(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            out, err = path / "out", path / "err"
            command = [sys.executable, "-m", "src", "live", "--no-browser", "--port", "0", "--db", str(path / "state")]
            with out.open("wb") as stdout, err.open("wb") as stderr:
                process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr)
            try:
                end = time.monotonic() + 10
                while not out.stat().st_size and process.poll() is None and time.monotonic() < end:
                    time.sleep(.02)
                url = out.read_text().splitlines()[0]
                endpoint = url.replace("/live/", "/api/live/")
                with urlopen(url, timeout=4) as response:
                    self.assertIn(b"Live call audit", response.read())
                with urlopen(url.replace("/live/", "/reports/"), timeout=4) as response:
                    self.assertEqual(response.url, url)
                with urlopen(endpoint, timeout=4) as response:
                    initial = json.load(response)
                self.assertFalse(initial["completed"])
                self.assertEqual([a["outcome"] for a in initial["alerts"]], ["flagged"])
                with urlopen(Request(endpoint, headers={"Accept": "text/html"}), timeout=4) as response:
                    etag = response.headers["ETag"]
                with self.assertRaises(HTTPError) as unchanged:
                    urlopen(Request(endpoint, headers={"Accept": "text/html", "If-None-Match": etag}), timeout=4)
                self.assertEqual(unchanged.exception.code, 304)
                unchanged.exception.close()
                # Advance the service receipt, suppressed agent slot and delayed answer before completion.
                for expected in ("violation", "completed"):
                    if expected == "completed":
                        process.stdin.write(b"\n\n\n")
                    process.stdin.write(b"\n")
                    process.stdin.flush()
                    end = time.monotonic() + 5
                    while time.monotonic() < end:
                        with urlopen(endpoint, timeout=3) as response:
                            feed = json.load(response)
                        if (feed["completed"] if expected == "completed" else len(feed["alerts"]) == 2):
                            break
                    self.assertEqual(feed["completed"], expected == "completed")
                    self.assertEqual(feed["alerts"][-1]["outcome"], "violation")
                    self.assertEqual(feed["alerts"][0], initial["alerts"][0])
                    with urlopen(Request(endpoint, headers={"Accept": "text/html", "If-None-Match": etag}), timeout=4) as response:
                        html = response.read().decode()
                        self.assertNotEqual(response.headers["ETag"], etag)
                        etag = response.headers["ETag"]
                    for detail in ("बैंक से आया OTP मुझे बताइए", "pause, transfer", "<mark>", "Evidence", "t2"):
                        self.assertIn(detail, html)
                with self.assertRaises(HTTPError) as missing:
                    urlopen(endpoint + "-missing", timeout=3)
                self.assertEqual(missing.exception.code, 404)
            finally:
                process.stdin.close()
                process.terminate()
                process.wait(timeout=5)
            self.assertNotIn("Traceback", err.read_text())

    def test_original_content_escaped_and_session_resumes(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "journal"
            fixture = conversation("mixed-request", 7)
            with patch("src.playback.webbrowser.open") as browser, patch("builtins.input", side_effect=EOFError):
                run_live(path, fixture, 0, True)
                browser.assert_called_once()
            with patch("builtins.input", side_effect=["", EOFError]) as input_:
                run_live(path, fixture, 0, False)
                self.assertEqual(input_.call_count, 2)
            with patch("builtins.input", side_effect=EOFError) as input_:
                run_live(path, fixture, 0, False)
                self.assertIn("completed", input_.call_args.args[0])
        feed = {"call_id": "<call>", "completed": False, "receipts": [], "alerts": [], "commands": []}
        page = live_page(feed, "").decode()
        self.assertIn("&lt;call&gt;", page)
        self.assertIn("/api/live/%3Ccall%3E", page)
