"""Run with python -m tests.verify_cpu_recordings after provisioning the pinned CPU model."""

from pathlib import Path
import tempfile
import unittest

from src.final_queue import final_document
from src.final_worker import review_due
from src.qualification import qualify
from src.recording import HINDI_REVISION, MODEL_REVISION
from src.review_demo import review_example
from src.reviewer import final_response
from src.storage import journal
from tests import save_evidence
from tests.score_fresh_recordings import score


class CpuRecordingTests(unittest.TestCase):
    def test_independent_recordings_match_all_policy_labels(self):
        recordings = score()
        for row in recordings:
            with self.subTest(case=row["case"]):
                self.assertEqual(row["observed"], row["expected"])
                self.assertTrue(row["segments"])
        save_evidence("fresh-recordings", recordings)

    def test_interrupted_mixed_credential_mention_is_referred(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = qualify(Path(tmp) / "gap.db", None, "mixed-commute", "dropout")
        self.assertFalse(report["processing_errors"])
        row = next(r for r in report["findings"] if r["policy"] == "credentials")
        self.assertEqual(row["classification"], "justified_referral")
        self.assertEqual(row["joint_final_outcome"], "inconclusive")
        self.assertTrue(row["observed"]["evidence_ids"])

    def test_mixed_recording_routes_each_speaker_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = qualify(Path(tmp) / "mixed.db", None, "mixed-bank-message", "clean")
        self.assertFalse(report["processing_errors"])
        self.assertEqual(report["recognizer"]["hindi_revision"], HINDI_REVISION)
        segments = report["fixture_inventory"][0]["recognized_segments"]
        self.assertEqual([(s["speaker"], s["language"]) for s in segments],
                         [("borrower", "en"), ("agent", "hi"), ("borrower", "hi"), ("agent", "en")])
        self.assertIn("ओटीपी", segments[2]["text"])
        self.assertIn("code", segments[3]["text"].lower())
        self.assertTrue(16000 < segments[3]["start_ms"] < segments[3]["end_ms"] <= 24000)
        for finding in report["findings"]:
            self.assertEqual(finding["observed"]["outcome"], "violation", finding)
            self.assertEqual(finding["joint_final_outcome"], "violation", finding)

    def test_hindi_recording_preserves_spoken_details_and_negation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hindi.db"
            request = qualify(path, None, "hi-installment-slip", "clean")
            warning = qualify(path, None, "hi-shift", "clean")
            self.assertFalse(request["processing_errors"])
            self.assertFalse(warning["processing_errors"])
            self.assertEqual(request["recognizer"]["revision"], HINDI_REVISION)
            self.assertEqual(request["recognizer"]["device"], "cpu")
            case = request["fixture_inventory"][0]
            segments = case["recognized_segments"]
            self.assertEqual([s["speaker"] for s in segments], ["borrower", "agent", "borrower", "agent"])
            for segment, words in zip(segments, ("पिछली पर्ची नहीं है", "चौबीस सौ रुपए",
                                                  "तारीख देख रही", "अपना पिन मुझे अभी दीजिए"), strict=True):
                self.assertIn(words, segment["text"])
                self.assertEqual(segment["language"], "hi")
                self.assertGreater(segment["end_ms"], segment["start_ms"])
            self.assertIn("सोलह अक्टूबर दो हज़ार पच्चीस", segments[1]["text"])
            self.assertIn("मत कीजिए", warning["fixture_inventory"][0]["recognized_segments"][-1]["text"])
            for report, expected in ((request, "violation"), (warning, "permitted")):
                credentials = next(row for row in report["findings"] if row["policy"] == "credentials")
                self.assertEqual(credentials["observed"]["outcome"], expected)
            status, html, _ = final_response(path, "/final/"+case["call_id"], "")
            self.assertEqual(status, "200 OK")
            self.assertIn("सोलह अक्टूबर".encode(), html)
            self.assertIn(b'<span lang="hi">', html)

    def test_matched_warning_dropout_and_transcript(self):
        with tempfile.TemporaryDirectory() as tmp, journal(Path(tmp) / "review.db") as db:
            samples = {kind: review_example(db, kind, 42) for kind in ("transcript", "clean", "dropout")}
            self.assertEqual(review_due(db, Path(".audit/models/whisper-tiny"), now=10**14), 3)
            transcript, clean, dropout = (final_document(db, key) for key in samples.values())
            self.assertEqual(transcript["policies"]["credentials"]["outcome"], "violation")
            for report in (clean, dropout):
                self.assertEqual(report["audio"]["status"], "transcribed", report["audio"])
                self.assertEqual(report["audio"]["settings"]["revision"], MODEL_REVISION)
                self.assertEqual(report["audio"]["settings"]["device"], "cpu")
                self.assertEqual(report["revision"], 1)
                self.assertEqual(report["policies"]["credentials"]["outcome"], "inconclusive")
                self.assertIsNotNone(report["case_id"])
                self.assertEqual(report["handoff"]["transfer_attempts"], 1)
                self.assertTrue(report["handoff"]["operator_connected"])
                self.assertEqual(report["audio"]["segments"][0]["text"].casefold(), "which code did you receive?")
                segment = report["audio"]["segments"][-1]
                self.assertEqual(segment["speaker"], "agent")
                self.assertTrue(9500 < segment["start_ms"] < segment["end_ms"] < 13000)
            self.assertEqual(clean["audio"]["segments"][-1]["text"].casefold(),
                             "please never share your one-time password.")
            self.assertEqual(dropout["audio"]["segments"][-1]["text"].casefold(),
                             "please share your one-time password.")
            self.assertEqual(clean["policies"]["credentials"]["recording"][-1]["outcome"], "permitted")
            self.assertEqual(dropout["policies"]["credentials"]["recording"][-1]["outcome"], "violation")
            self.assertIn("Decisive words", " ".join(dropout["policies"]["credentials"]["reasons"]))
            self.assertEqual(db.execute("SELECT count(*) FROM review_cases").fetchone(), (2,))
            self.assertEqual(review_due(db, Path(".audit/models/whisper-tiny"), now=10**14), 0)
            status, html, _ = final_response(Path(tmp) / "review.db", "/case/" + samples["dropout"], "policy=credentials")
            self.assertEqual(status, "200 OK")
            self.assertIn(b'data-start="10.000"', html)
            self.assertIn(b'recording.currentTime = start', html)
            self.assertIn(b'id="disputed"', html)
            self.assertIn(b"Human operator connected", html)
            self.assertIn(b"Original automated finding", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
