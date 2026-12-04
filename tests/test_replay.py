import json
import tempfile
import unittest
from pathlib import Path

from src.final_review import report_for
from src.ingestion import receive
from src.simulation import Event, MANIFEST, sample
from src.storage import history, journal


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "nested" / "audit.sqlite3"
        self.call, self.events = sample()

    def test_manifest_identity_and_transcript(self):
        fixture = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(self.call, "reminder-en-v1-42")
        self.assertEqual(sample(42), sample())
        self.assertNotEqual(sample(-1)[0], self.call)
        self.assertEqual(self.events, tuple(Event(**row) for row in fixture["events"]))
        self.assertEqual([e.at_ms for e in self.events], [0, 2500, 5000, 7200])

    def test_restart_replay_and_publication(self):
        with journal(self.path) as db:
            self.assertIsNone(report_for(db, self.call))
            receive(db, self.call, 1, self.events[0])
        with journal(self.path) as db:
            self.assertEqual(history(db, self.call), self.events[:1])
            self.assertIsNone(report_for(db, self.call))
            for sequence, event in enumerate(self.events, 1):
                receive(db, self.call, sequence, event)
            report = report_for(db, self.call)
            self.assertEqual((report.call_id, report.duration_ms, report.turns),
                             (self.call, 7200, self.events[:-1]))
        with journal(self.path) as db:
            for sequence, event in enumerate(self.events, 1):
                receive(db, self.call, sequence, event)
            self.assertEqual(history(db, self.call), self.events)
            self.assertEqual(report_for(db, self.call), report)
            self.assertIsNone(report_for(db, "another-call"))

    def test_invalid_events_preserve_journal(self):
        with journal(self.path) as db:
            for call, seq, event in [
                (" ", 1, self.events[0]), (self.call, 0, self.events[0]),
                (self.call, 2, self.events[0]), (self.call, 1, Event("completed", 0)),
                (self.call, 1, Event("turn", -1, "agent", "Hello")),
                (self.call, 1, Event("turn", 0, "unknown", "Hello")),
                (self.call, 1, Event("turn", 0, "agent", " ")),
                (self.call, 1, Event("completed", 1, "agent", "Hello")),
                (self.call, 1, Event("other", 0)),
            ]:
                with self.subTest(call=call, seq=seq, event=event), self.assertRaises(ValueError):
                    receive(db, call, seq, event)
            self.assertEqual(history(db, self.call), ())
            turn = Event("turn", 10, "borrower", "नमस्ते")
            receive(db, self.call, 1, turn)
            for seq, event in [(1, self.events[0]), (2, Event("completed", 9))]:
                with self.assertRaises(ValueError):
                    receive(db, self.call, seq, event)
            receive(db, self.call, 2, Event("completed", 10))
            with self.assertRaises(ValueError):
                receive(db, self.call, 3, turn)
            self.assertEqual(history(db, self.call), (turn, Event("completed", 10)))
