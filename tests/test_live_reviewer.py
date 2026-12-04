import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from src.live_samples import conversation
from src.playback import run_live
from src.live_view import live_page


class ReviewerTests(unittest.TestCase):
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
                with urlopen(endpoint, timeout=4) as response:
                    initial = json.load(response)
                self.assertFalse(initial["completed"])
                self.assertEqual([a["outcome"] for a in initial["alerts"]], ["flagged"])
                for expected in ("violation", "completed"):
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
                    with urlopen(Request(endpoint, headers={"Accept": "text/html"}), timeout=4) as response:
                        html = response.read().decode()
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
