import io
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPConnection
from pathlib import Path
from time import perf_counter, sleep
from unittest.mock import patch
from urllib.parse import urlsplit

from src.__main__ import main
from src.final_review import Report
from src.measurements import evaluate, replay
from src.reviewer import render
from src.simulation import Event, sample
from src.storage import history, journal

ROOT = Path(__file__).resolve().parents[1]


class ApplicationTests(unittest.TestCase):
    def test_evaluation_and_benchmark_modes(self):
        for mode in ("evaluate", "benchmark"):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([mode, "--seed", "73"]), 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["call_id"], "reminder-en-v1-73")
            if mode == "evaluate":
                self.assertTrue(result["passed"])
                self.assertEqual(result["events"], 4)
                self.assertEqual(result["fixture_checks"], {"variants": 36, "failures": [], "passed": True})
            else:
                self.assertEqual((result["calls"], result["turns"]), (1, 3))
                self.assertGreater(result["elapsed_ms"], 0)

    def test_failed_evaluation_is_visible(self):
        with patch("src.measurements.history", return_value=()):
            self.assertFalse(evaluate(42)["passed"])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["evaluate"]), 1)

    def test_incomplete_fixture_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("src.measurements.sample", return_value=("unfinished", sample()[1][:-1])):
                with self.assertRaisesRegex(ValueError, "without a completed report"):
                    replay(Path(directory) / "audit.sqlite3", None)

    def test_safe_original_text_and_time(self):
        report = Report("call<&", 750, (Event("turn", 125, "borrower", "<tag> नमस्ते & hello"),))
        page = render(report).decode()
        for required in ("call&lt;&amp;", "&lt;tag&gt; नमस्ते &amp; hello", "0.125 s", "0.750 s",
                         "Borrower", "Completed", "Unevaluated"):
            self.assertIn(required, page)
        self.assertNotIn("<tag>", page)

    def test_cli_errors_and_browser_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "demo.sqlite3"
            errors = io.StringIO()
            with redirect_stderr(errors):
                for args in (["--port", "-1"], ["--port", "65536"], ["unrecognized"]):
                    with self.assertRaises(SystemExit) as failure:
                        main(args)
                    self.assertEqual(failure.exception.code, 2)
                self.assertEqual(main(["--db", directory]), 1)
            self.assertIn("Audit failed:", errors.getvalue())
            with patch("src.__main__.server") as make_http, patch("src.__main__.webbrowser.open") as launch:
                http = make_http.return_value.__enter__.return_value
                http.server_port = 8765
                http.serve_forever.side_effect = KeyboardInterrupt
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(main(["--db", str(path)]), 0)
                launch.assert_called_once_with("http://127.0.0.1:8765/reports/reminder-en-v1-42")

    def test_command_to_report_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            db_path = folder / "sample.sqlite3"
            command = [sys.executable, "-m", "src", "--db", str(db_path), "--port", "0", "--no-browser"]
            pages = []
            for run in range(2):
                output, errors = folder / f"{run}.out", folder / f"{run}.err"
                start = perf_counter()
                with output.open("wb") as out, errors.open("wb") as err:
                    process = subprocess.Popen(command, cwd=ROOT, stdout=out, stderr=err)
                try:
                    while not output.stat().st_size and process.poll() is None and perf_counter() - start < 10:
                        sleep(.01)
                    self.assertIsNone(process.poll(), errors.read_text())
                    url = urlsplit(output.read_text().strip())
                    self.assertEqual((url.hostname, url.path), ("127.0.0.1", "/reports/reminder-en-v1-42"))
                    http = HTTPConnection(url.hostname, url.port, timeout=5)
                    idle_tab = socket.create_connection((url.hostname, url.port), timeout=5)
                    try:
                        http.request("GET", "/")
                        welcome = http.getresponse()
                        self.assertEqual((welcome.status, welcome.getheader("Location")), (302, url.path))
                        welcome.read()
                        http.request("GET", url.path)
                        response = http.getresponse()
                        self.assertEqual(response.status, 200)
                        page = response.read().decode()
                        elapsed = perf_counter() - start
                        self.assertLess(elapsed, 180)
                        print(f"Command to report ({'existing' if run else 'fresh'} journal): {elapsed:.3f} s")
                        pages.append(page)
                        for event in sample()[1][:-1]:
                            self.assertIn(event.text, page)
                        for method, route, status in [("GET", "/reports/missing", 404),
                                                       ("GET", "/unknown", 404), ("POST", url.path, 405)]:
                            http.request(method, route)
                            response = http.getresponse()
                            self.assertEqual(response.status, status)
                            response.read()
                    finally:
                        http.close()
                        idle_tab.close()
                finally:
                    process.terminate()
                    process.wait(timeout=5)
                self.assertNotIn("Traceback", errors.read_text())
            self.assertEqual(pages[0], pages[1])
            with journal(db_path) as db:
                call_id, events = sample()
                self.assertEqual(history(db, call_id), events)
