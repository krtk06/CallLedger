from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from src.__main__ import main
from src.handoff_samples import BRANCHES, handoff_fixture
from src.live import live_feed
from src.reviewer import respond
from src.storage import journal


class HandoffReviewerTests(unittest.TestCase):
    def test_complete_browser_examples_and_evidence_links(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.db"
            with patch("src.__main__.server") as serve, redirect_stdout(StringIO()) as output:
                serve.return_value.__enter__.return_value.server_port = 8080
                serve.return_value.__enter__.return_value.serve_forever.side_effect = KeyboardInterrupt
                self.assertEqual(main(["handoff", "--handoff", "rejected-accept", "--db", str(path), "--no-browser"]), 0)
            _, selected, _, links = serve.call_args.args
            self.assertEqual(urlsplit(output.getvalue().strip()).path, "/live/" + selected)
            self.assertEqual(selected, handoff_fixture("rejected-accept", None).call.call_id)
            self.assertEqual(len(links), 6)
            with journal(path) as db:
                for branch, (label, call_id) in zip(BRANCHES, links, strict=True):
                    with self.subTest(branch=branch):
                        statuses = []
                        page = b"".join(respond(path, selected, {"REQUEST_METHOD": "GET", "PATH_INFO": "/live/"+call_id},
                                                lambda status, headers: statuses.append(status), examples=links)).decode()
                        self.assertEqual(statuses, ["200 OK"])
                        self.assertIn("Human handoff", page)
                        self.assertIn("Triggered by", page)
                        self.assertIn("Handoff examples", page)
                        self.assertIn(BRANCHES[branch], page)
                        for name, linked in links:
                            self.assertIn(f'<a href="/live/{linked}">{name}</a>', page)
                        record = live_feed(db, call_id)["handoff"]
                        self.assertEqual(len(record["requests"]), 2 + record["callbacks"])
                        self.assertTrue(all(req["acknowledged"] for req in record["requests"]))
                        for event in record["trace"]:
                            self.assertEqual(page.count('id="' + event["event_id"] + '"'), 1)
                        if record["callbacks"]:
                            callback = record["requests"][-1]
                            self.assertEqual(callback["kind"], "callback")
                            self.assertEqual(callback["issued_ms"], 15500)
                            self.assertIn(callback["acceptance_id"], [e["event_id"] for e in record["trace"]])
                        self.assertNotIn("Let me continue with your reminder.", page)

    def test_interactive_resume_uses_source_positions_and_leaves_borrower_waiting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "live.db"
            args = ["live", "--handoff", "unavailable-wait", "--db", str(path), "--port", "0", "--no-browser"]
            with patch("builtins.input", side_effect=["", "", "", EOFError]), redirect_stdout(StringIO()) as out:
                self.assertEqual(main(args), 0)
            self.assertIn("scheduled turn was suppressed", out.getvalue())
            fixture = handoff_fixture("unavailable-wait", None)
            with journal(path) as db:
                self.assertEqual(live_feed(db, fixture.call.call_id)["handoff"]["stage"], "queue_entered")
            with patch("src.playback.server") as server, patch("builtins.input", return_value="") as prompts:
                server.return_value.__enter__.return_value.serve_forever.return_value = None
                with redirect_stdout(StringIO()):
                    self.assertEqual(main(args), 0)
            self.assertEqual(prompts.call_count, 2)
            with journal(path) as db:
                feed = live_feed(db, fixture.call.call_id)
                self.assertEqual(feed["handoff"]["stage"], "keep_waiting")
                self.assertEqual(feed["handoff"]["callbacks"], 0)
                self.assertTrue(feed["handoff"]["queued"])
                self.assertFalse(feed["completed"])
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                main(["contracts", "--handoff", "answered"])
