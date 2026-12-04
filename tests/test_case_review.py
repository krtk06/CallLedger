from html import unescape
from io import BytesIO
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import urlencode

from src.case_review import ReviewConflict, case_context, review_queue, save_assessment
from src.contracts import Receipt, Verification
from src.final_queue import final_document
from src.final_worker import review_due
from src.fixtures import scenario
from src.ingestion import accept
from src.live import RULE_VERSION
from src.reviewer import respond
from src.storage import journal


class CaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "review.db"
        self.model = self.path.parent / "model"
        self.fixture = scenario("a", "absent", "on-time", audit_version=RULE_VERSION)
        self.key = self.fixture.call.call_id
        with journal(self.path) as db:
            for event in self.fixture.events:
                accept(db, self.fixture.call, event)
            review_due(db, self.model, now=10**14)

    def request(self, route, body=None):
        path, _, query = route.partition("?")
        env = {"PATH_INFO": path, "QUERY_STRING": query, "REQUEST_METHOD": "GET"}
        if body is not None:
            data = urlencode(body).encode()
            env.update(REQUEST_METHOD="POST", CONTENT_LENGTH=str(len(data)),
                       CONTENT_TYPE="application/x-www-form-urlencoded", **{"wsgi.input": BytesIO(data)})
        status = []
        result = b"".join(respond(self.path, self.key, env, lambda s, h: status.append((s, dict(h)))))
        return *status[0], result.decode()

    def test_transcript_referral_can_be_saved_and_reopened(self):
        route = "/case/" + self.key
        status, _, queue = self.request("/queue")
        self.assertEqual(status, "200 OK")
        self.assertIn(route + "?policy=disclosure", queue)
        status, _, page = self.request(route)
        self.assertEqual(status, "200 OK")
        self.assertIn('id="disputed"', page)
        self.assertIn("Your scheduled installment is USD 945.60", page)
        self.assertIn("Yes, please go ahead.", page)
        self.assertNotIn("<audio", page)
        self.assertIn("Original automated finding · inconclusive", page)
        form = {k: unescape(v) for k, v in re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]+)">', page)}
        form.update(outcome="violation", note="Confirmed <sample> evidence.")
        self.assertEqual(self.request(route + "/assessment", {**form, "token": "wrong"})[0], "403 Forbidden")
        self.assertEqual(self.request(route + "/assessment", {**form, "outcome": "unknown"})[0], "400 Bad Request")
        self.assertEqual(self.request(route + "/assessment", {**form, "unexpected": "x"})[0], "400 Bad Request")
        for _ in range(2):
            status, headers, _ = self.request(route + "/assessment", form)
            self.assertEqual(status, "303 See Other")
        _, _, page = self.request(headers["Location"])
        self.assertIn("Assessment saved.", page)
        _, _, page = self.request(route)
        self.assertIn("Confirmed &lt;sample&gt; evidence.", page)
        self.assertIn("Violation confirmed", page)
        self.assertIn("Original automated finding · inconclusive", page)
        self.assertIn("Assessment saved", self.request("/queue")[2])
        with journal(self.path) as db:
            self.assertEqual(len(case_context(db, self.key)["assessments"]), 1)
            self.assertEqual(final_document(db, self.key)["policies"]["disclosure"]["outcome"], "inconclusive")
        self.assertEqual(self.request(route + "?policy=credentials")[0], "404 Not Found")

    def test_late_automated_review_preserves_human_history(self):
        with journal(self.path) as db:
            original = final_document(db, self.key, 1)
            self.assertEqual(save_assessment(db, self.key, "disclosure", 1, 0, "inconclusive", "Missing verification"), 1)
            late = Receipt("late-verification", self.key, len(self.fixture.events)+1, "verification", 3000, 11000,
                           Verification(True, 3000, "test/ivr", True))
            accept(db, self.fixture.call, late)
            self.assertEqual(review_due(db, self.model, now=10**14), 1)
            self.assertEqual(review_due(db, self.model, now=10**14), 0)
            with self.assertRaises(ReviewConflict):
                save_assessment(db, self.key, "disclosure", 1, 1, "violation", "Stale")
            self.assertEqual(save_assessment(db, self.key, "disclosure", 2, 1, "permitted", "Reviewed late record"), 2)
        with journal(self.path) as db:
            case = case_context(db, self.key)
            self.assertEqual(case["original"], original)
            self.assertEqual(case["latest"]["policies"]["disclosure"]["outcome"], "permitted")
            self.assertEqual([a["report_revision"] for a in case["assessments"]], [2, 1])
            self.assertEqual(len(review_queue(db)), 1)
        _, _, page = self.request("/case/" + self.key)
        self.assertIn("Latest automated finding · permitted", page)
        self.assertIn("Missing verification", page)
        self.assertIn("Reviewed late record", page)
