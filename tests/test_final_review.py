from pathlib import Path
from array import array
from io import BytesIO
from threading import Event
from time import monotonic, sleep
import tempfile
import unittest
import wave
from unittest.mock import patch

from src.contracts import Receipt, Turn, Verification
from src.final_assessment import assess_turns, reconcile
from src.final_queue import attach_recording, final_document
from src.final_worker import retry_recording, review_due, review_worker, worker_loop
from src.fixtures import ROOT, scenario
from src.ingestion import accept
from src.live import RULE_VERSION
from src.review_demo import review_example
from src.reviewer import final_response, recording_range
from src.storage import journal


class FinalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "review.db"
        self.model = Path(folder.name) / "unconfigured-model"
        self.now = 10**14

    def test_concurrent_evidence_invalidates_snapshot_and_publishes_once(self):
        fixture = scenario("a", "absent", "on-time", audit_version=RULE_VERSION)
        key = fixture.call.call_id
        late = Receipt("during-review", key, len(fixture.events)+1, "verification", 3000, 11000,
                       Verification(True, 3000, "test/ivr", True))
        with journal(self.path) as publisher, journal(self.path) as intake:
            for event in fixture.events:
                accept(intake, fixture.call, event)

            def evidence_during_review(db, call_id, turns, known):
                self.assertFalse(any(event.event_id == late.event_id for event in known))
                accept(intake, fixture.call, late)
                return assess_turns(db, call_id, turns, known)

            with patch("src.final_worker.assess_turns", side_effect=evidence_during_review):
                self.assertEqual(review_due(publisher, self.model, now=self.now), 0)
            self.assertEqual(final_document(publisher, key)["status"], "pending")

            def competing_publish(transcript, recorded, potential, audio, alerts):
                with patch("src.final_worker.reconcile", wraps=reconcile):
                    self.assertEqual(review_due(intake, self.model, now=self.now), 1)
                return reconcile(transcript, recorded, potential, audio, alerts)

            with patch("src.final_worker.reconcile", side_effect=competing_publish):
                self.assertEqual(review_due(publisher, self.model, now=self.now), 0)
            report = final_document(publisher, key)
            self.assertEqual(report["revisions"], [1])
            self.assertEqual(report["through_sequence"], late.sequence)
            self.assertEqual(report["policies"]["disclosure"]["outcome"], "permitted")

    def test_wait_late_evidence_and_permanent_case(self):
        fixture = scenario("a", "absent", "on-time", audit_version=RULE_VERSION)
        key = fixture.call.call_id
        with journal(self.path) as db:
            for event in fixture.events:
                with patch("src.final_queue.wall_ms", return_value=1000):
                    accept(db, fixture.call, event)
            self.assertEqual(final_document(db, key), {"call_id": key, "status": "pending"})
            self.assertEqual(review_due(db, self.model, now=1499), 0)
            with patch("src.final_worker.wall_ms", return_value=1510):
                self.assertEqual(review_due(db, self.model, now=1500), 1)
            first = final_document(db, key, 1)
            self.assertEqual(first["timing"]["available_after_ms"], 510)
            self.assertEqual(first["policies"]["disclosure"]["outcome"], "inconclusive")
            self.assertEqual(first["case_id"], key)
            late = Receipt("late", key, len(fixture.events)+1, "verification", 3000, 11000,
                           Verification(True, 3000, "test/ivr", True))
            accept(db, fixture.call, late)
            accept(db, fixture.call, late)
            self.assertTrue(final_document(db, key)["reassessment_pending"])
        with journal(self.path) as db:
            self.assertEqual(review_due(db, self.model, now=self.now), 1)
            self.assertEqual(review_due(db, self.model, now=self.now), 0)
            latest = final_document(db, key)
            self.assertEqual((latest["previous_revision"], latest["case_id"], latest["revisions"]), (1, key, [1, 2]))
            self.assertEqual(latest["policies"]["disclosure"]["outcome"], "permitted")
            self.assertIn("late", latest["policies"]["disclosure"]["transcript"][0]["evidence_ids"])
            self.assertEqual(final_document(db, key, 1), first)
            self.assertEqual(db.execute("SELECT * FROM final_case_policies").fetchall(), [(key, "disclosure", 1)])
            self.assertEqual(db.execute("SELECT count(*) FROM review_cases").fetchone(), (1,))
        for suffix, markup in (("/final/"+key, b"Revision 2"), ("/case/"+key, b"Review case")):
            status, html, _ = final_response(self.path, suffix, "")
            self.assertEqual(status, "200 OK")
            self.assertIn(markup, html)
        self.assertEqual(final_response(self.path, "/final/"+key, "revision=999")[0], "404 Not Found")
        self.assertEqual(final_response(self.path, "/final/"+key, "revision=oops")[0], "400 Bad Request")

    def test_audio_range_boundaries(self):
        audio = b"0123456789"
        for request, expected, bounds in (("bytes=0-2", b"012", "bytes 0-2/10"),
                                          ("bytes=7-", b"789", "bytes 7-9/10"),
                                          ("bytes=-3", b"789", "bytes 7-9/10"),
                                          ("bytes=8-98", b"89", "bytes 8-9/10")):
            status, data, headers = recording_range(audio, request)
            self.assertEqual((status, data, dict(headers)["Content-Range"]), ("206 Partial Content", expected, bounds))
        for request in ("bytes=10-", "bytes=3-2", "bytes=-0", "bytes=a-b", "bytes=-"):
            status, data, headers = recording_range(audio, request)
            self.assertEqual((status, data, dict(headers)["Content-Range"]),
                             ("416 Range Not Satisfiable", b"", "bytes */10"))
        self.assertEqual(recording_range(audio, ""), ("200 OK", audio, [("Accept-Ranges", "bytes")]))

    def test_full_conversation_adds_linked_violation(self):
        fixture = scenario("a", "absent", "absent", audit_version=RULE_VERSION)
        turns = (("agent", "Please read me the code."), ("borrower", "The code you asked for was my OTP."))
        key = fixture.call.call_id
        with journal(self.path) as db:
            for n, (speaker, text) in enumerate(turns, 1):
                accept(db, fixture.call, Receipt(f"r{n}", key, n, "turn", n*1000, n*1000, Turn(f"t{n}", n, speaker, text)))
            accept(db, fixture.call, Receipt("end", key, 3, "completed", 3000, 3000, None))
            review_due(db, self.model, now=self.now)
            report = final_document(db, key)
            credentials = report["policies"]["credentials"]
            self.assertEqual(credentials["outcome"], "violation")
            self.assertEqual(credentials["new_violations"][0]["evidence_ids"], ["r1", "r2"])
            self.assertEqual(credentials["live_reconciliation"][0]["live_outcome"], "flagged")
            self.assertEqual(db.execute("SELECT count(*) FROM commands").fetchone(), (0,))

    def test_audio_dropout_attribution_and_failure_recovery(self):
        sample = ROOT / "recordings/handoff-dropout.wav"
        segments = [{"id": "r1", "speaker": "agent", "start_ms": 5000, "end_ms": 6800, "text": "Which code did you receive?",
                     "avg_logprob": -.5},
                    {"id": "r2", "speaker": "agent", "start_ms": 10000, "end_ms": 12200, "text": "Please share your one-time password.",
                     "avg_logprob": -.5}]
        recognition = {"status": "transcribed", "settings": {"device": "cpu", "engine": "faster-whisper",
                                                            "revision": "internal-model-hash"}, "segments": segments,
                       "digital_gaps": [{"speaker": "agent", "start_ms": 10500, "end_ms": 10900}]}
        with journal(self.path) as db:
            plain = review_example(db, "transcript", 42)
            audio = review_example(db, "dropout", 42)
            self.assertEqual(review_example(db, "dropout", 42), audio)
            with patch("src.final_worker.transcribe_recording", side_effect=RuntimeError("offline")):
                review_due(db, self.model, now=self.now)
            failed = final_document(db, audio, 1)
            self.assertEqual((failed["status"], failed["audio"]["status"]), ("complete", "failed"))
            _, failure_page, _ = final_response(self.path, "/final/"+audio, "revision=1")
            self.assertIn(b"Transcription failed.", failure_page)
            self.assertNotIn(b"RuntimeError", failure_page)
            self.assertEqual(final_document(db, plain)["policies"]["credentials"]["outcome"], "violation")
            self.assertTrue(retry_recording(db, audio))
            self.assertFalse(retry_recording(db, audio))
            with patch("src.final_worker.transcribe_recording", return_value=recognition) as transcribe:
                self.assertEqual(review_due(db, self.model, now=self.now), 1)
                transcribe.assert_called_once()
            assessed = final_document(db, audio)
            self.assertEqual(assessed["case_id"], audio)
            self.assertEqual(assessed["revision"], 2)
            self.assertTrue(assessed["handoff"]["operator_connected"])
            self.assertEqual(assessed["handoff"]["transfer_attempts"], 1)
            credential = assessed["policies"]["credentials"]
            self.assertEqual(credential["outcome"], "inconclusive")
            self.assertIn("Decisive words", " ".join(credential["reasons"]))
            self.assertEqual(credential["recording"][-1]["turn_ids"], ["r1", "r2"])
            self.assertEqual(db.execute("SELECT count(*) FROM review_cases").fetchone(), (1,))
            with self.assertRaises(ValueError):
                attach_recording(db, audio, sample, ("borrower", "agent"))
            with self.assertRaises(ValueError):
                attach_recording(db, audio, sample, ("agent", "agent"))
            bad = self.path.parent / "corrupt.wav"
            bad.write_bytes(b"not a wave")
            with self.assertRaisesRegex(ValueError, "Invalid PCM"):
                attach_recording(db, audio, bad, ("agent", "borrower"))
        status, body, mime = final_response(self.path, "/recordings/"+audio, "")
        self.assertEqual((status, mime, body), ("200 OK", "audio/wav", sample.read_bytes()))
        status, body, mime = final_response(self.path, "/recordings/"+audio, "mix=mono")
        with wave.open(BytesIO(body)) as mix, wave.open(str(sample)) as source:
            self.assertEqual((status, mime, mix.getnchannels()), ("200 OK", "audio/wav", 1))
            self.assertEqual(mix.getnframes(), source.getnframes())
            stereo = array("h")
            stereo.frombytes(source.readframes(source.getnframes()))
            self.assertEqual(mix.readframes(mix.getnframes()), stereo[::2].tobytes())
        status, html, _ = final_response(self.path, "/final/"+audio, "")
        self.assertEqual(status, "200 OK")
        for text in (b"Credentials", b"inconclusive", b"Human operator connected", b"Call recording", b"<audio", b"Recording at 10.000 s"):
            self.assertIn(text, html)
        for metadata in (b"faster-whisper", b"internal-model-hash", b"handoff-dropout.wav"):
            self.assertNotIn(metadata, html)
        self.assertEqual(assessed["audio"]["settings"]["revision"], "internal-model-hash")

    def test_worker_publishes_and_stops(self):
        with journal(self.path) as db:
            key = review_example(db, "transcript", 7)
            db.execute("UPDATE final_jobs SET ready_ms=0")
            db.commit()
        with review_worker(self.path, self.model):
            until = monotonic() + 5
            while monotonic() < until:
                with journal(self.path) as db:
                    if final_document(db, key)["status"] == "complete":
                        break
                sleep(.05)
            else:
                self.fail("Background report was never published")
        stop = Event()
        stop.set()
        worker_loop(self.path, self.model, stop)

    def test_transcript_worker_publishes_while_recording_waits(self):
        started, release = Event(), Event()

        def blocked_recognition(*args):
            started.set()
            if not release.wait(5):
                raise RuntimeError("Timed out waiting for test recognition release")
            return {"status": "transcribed", "settings": {}, "segments": [], "digital_gaps": []}

        with journal(self.path) as db:
            recording = review_example(db, "clean", 503)
            db.execute("UPDATE final_jobs SET ready_ms=0")
            db.commit()
        with patch("src.final_worker.transcribe_recording", side_effect=blocked_recognition) as transcribe:
            with review_worker(self.path, self.model):
                try:
                    self.assertTrue(started.wait(3))
                    with journal(self.path) as db:
                        plain = review_example(db, "transcript", 503)
                        until = monotonic() + 3
                        while monotonic() < until and final_document(db, plain)["status"] == "pending":
                            sleep(.025)
                        self.assertEqual(final_document(db, plain)["status"], "complete")
                        self.assertEqual(final_document(db, recording)["status"], "pending")
                        release.set()
                        until = monotonic() + 3
                        while monotonic() < until and final_document(db, recording)["status"] == "pending":
                            sleep(.025)
                        self.assertEqual(final_document(db, recording)["audio"]["status"], "transcribed")
                        self.assertEqual(final_document(db, recording)["revisions"], [1])
                        self.assertEqual(final_document(db, plain)["revisions"], [1])
                finally:
                    release.set()
            transcribe.assert_called_once()

    def test_retranscription_publishes_a_new_revision(self):
        with journal(self.path) as db:
            key = review_example(db, "clean", 31)
            old = {"status": "transcribed", "settings": {"revision": "old"}, "segments": [], "digital_gaps": []}
            new = {**old, "settings": {"revision": "new"}}
            with patch("src.final_worker.transcribe_recording", side_effect=[old, new]) as transcribe:
                self.assertEqual(review_due(db, self.model, now=self.now), 1)
                original = final_document(db, key, 1)
                self.assertFalse(retry_recording(db, key))
                self.assertTrue(retry_recording(db, key, allow_success=True))
                self.assertFalse(retry_recording(db, key, allow_success=True))
                self.assertTrue(final_document(db, key)["reassessment_pending"])
                self.assertEqual(review_due(db, self.model, now=self.now), 1)
                self.assertEqual(review_due(db, self.model, now=self.now), 0)
                self.assertEqual(transcribe.call_count, 2)
            self.assertEqual(final_document(db, key, 1), original)
            current = final_document(db, key)
            self.assertEqual(current["revisions"], [1, 2])
            self.assertEqual(current["audio"]["digest"], original["audio"]["digest"])
            self.assertEqual(current["audio"]["settings"]["revision"], "new")

    def test_recording_retry_invalidates_in_flight_report(self):
        old = {"status": "transcribed", "settings": {"revision": "old"}, "segments": [], "digital_gaps": []}
        new = {**old, "settings": {"revision": "new"}}
        with journal(self.path) as publisher, journal(self.path) as reviewer:
            key = review_example(publisher, "clean", 31)

            def retry_during_reconciliation(*args):
                self.assertTrue(retry_recording(reviewer, key, allow_success=True))
                return reconcile(*args)

            with patch("src.final_worker.transcribe_recording", side_effect=[old, new]) as transcribe:
                with patch("src.final_worker.reconcile", side_effect=retry_during_reconciliation):
                    self.assertEqual(review_due(publisher, self.model, now=self.now), 0)
                self.assertEqual(final_document(publisher, key)["status"], "pending")
                self.assertEqual(review_due(publisher, self.model, now=self.now), 1)
                self.assertEqual(transcribe.call_count, 2)
            report = final_document(publisher, key)
            self.assertEqual(report["revisions"], [1])
            self.assertEqual(report["audio"]["settings"], new["settings"])

    def test_unattributed_recording_cannot_establish_speaker(self):
        with journal(self.path) as db:
            key = review_example(db, "clean", 12)
            recognition = {"status": "transcribed", "settings": {}, "digital_gaps": [],
                           "segments": [{"id": "unknown-1", "speaker": "unknown", "text": "Share your PIN.",
                                         "start_ms": 10000, "end_ms": 12000, "avg_logprob": -.4}]}
            with patch("src.final_worker.transcribe_recording", return_value=recognition):
                review_due(db, self.model, now=self.now)
            credentials = final_document(db, key)["policies"]["credentials"]
            self.assertEqual(credentials["outcome"], "inconclusive")
            self.assertIn("uncertain speaker attribution", " ".join(credentials["reasons"]))
            self.assertEqual(credentials["unattributed_recording"][0]["turn_ids"], ["unknown-1"])

    def test_recorded_repayment_quote_compares_both_fields(self):
        fixture = scenario("a", "on-time", "on-time", audit_version=RULE_VERSION)
        sample = ROOT / "recordings/handoff-clean.wav"
        with journal(self.path) as db:
            for event in fixture.events:
                accept(db, fixture.call, event)
            key = fixture.call.call_id
            attach_recording(db, key, sample, ("agent", "borrower"))
            recognition = {"status": "transcribed", "settings": {}, "digital_gaps": [],
                           "segments": [{"id": "recorded-1", "speaker": "agent", "start_ms": 5100, "end_ms": 7100,
                                         "text": "Your installment is USD 946.60 due December 2, 2015.",
                                         "avg_logprob": -.2}]}
            with patch("src.final_worker.transcribe_recording", return_value=recognition):
                review_due(db, self.model, now=self.now)
            policies = final_document(db, key)["policies"]
            self.assertEqual(policies["disclosure"]["outcome"], "permitted")
            self.assertEqual(policies["accuracy"]["outcome"], "inconclusive")
            finding = policies["accuracy"]["recording"][0]
            self.assertIn("946.60, record USD 945.60", finding["reason"])
            self.assertIn("2015-12-02, record 2015-12-01", finding["reason"])
            self.assertEqual(finding["evidence_ids"], ["recorded-1", key+"/installment"])
        _, page, _ = final_response(self.path, "/final/"+key, "")
        self.assertIn(b"Scheduled USD 945.60", page)
        self.assertIn(b"Verification succeeded", page)
        self.assertNotIn(b"valid_from", page)

    def test_final_comparison_matches_turn_times(self):
        def finding(at, outcome, key):
            return {"policy": "credentials", "outcome": outcome, "decisive_ms": at, "audio_span": [None, None],
                    "turn_ids": [key], "reason": "Example"}

        transcript = [finding(1000, "violation", "t1"), finding(5000, "permitted", "t2")]
        swapped = [finding(1000, "permitted", "a1"), finding(5000, "violation", "a2")]
        audio = {"status": "transcribed", "digital_gaps": [],
                 "segments": [{"id": key, "start_ms": at, "end_ms": at+500, "avg_logprob": -.3}
                              for key, at in (("a1", 1000), ("a2", 5000))]}
        self.assertEqual(reconcile(transcript, swapped, [], audio, [])["credentials"]["outcome"], "inconclusive")

    def test_publish_failure_reuses_durable_recognition(self):
        with journal(self.path) as db:
            key = review_example(db, "dropout", 18)
            recognition = {"status": "transcribed", "settings": {}, "segments": [], "digital_gaps": []}
            with patch("src.final_worker.transcribe_recording", return_value=recognition) as transcribe:
                db.execute("""CREATE TEMP TRIGGER reject_case BEFORE INSERT ON final_case_policies
                              BEGIN SELECT RAISE(ABORT, 'simulated publish interruption'); END""")
                from sqlite3 import IntegrityError
                with self.assertRaisesRegex(IntegrityError, "publish interruption"):
                    review_due(db, self.model, now=self.now)
                self.assertEqual(final_document(db, key)["status"], "pending")
                self.assertEqual(db.execute("SELECT count(*) FROM review_cases").fetchone(), (0,))
                db.execute("DROP TRIGGER reject_case")
                self.assertEqual(review_due(db, self.model, now=self.now), 1)
                self.assertEqual(final_document(db, key)["revision"], 1)
                transcribe.assert_called_once()
