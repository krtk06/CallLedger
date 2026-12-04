from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.contracts import Call, LoanFact, Observation, Receipt, Turn, Verification
from src.final_review import report_for
from src.ingestion import accept
from src.journaling import timeline
from src.storage import journal


class ContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.db"
        self.call = Call("a", "reminder", "mixed", "release-A", "rules-v1", "2015-11-30T12:00:00Z")
        self.turn = Receipt("a/turn", "a", 1, "turn", 5000, 5000,
                            Turn("t1", 1, "agent", "कुल balance?", 4900, 5200))
        self.fact = LoanFact("L", "1", "2015-11-01", "2015-12-02", "USD", "2015-12-01",
                             "945.60", "100.00", "845.60", "synthetic")

    def test_receipt_order_and_cutoff(self):
        events = (self.turn, Receipt("a/end", "a", 2, "completed", 5100, 5100, None),
                  Receipt("a/v", "a", 3, "verification", 3000, 8000, Verification(False, 3000, "ivr", True)),
                  Receipt("a/l", "a", 4, "loan", 0, 8000, self.fact),
                  Receipt("a/o", "a", 5, "observation", 8000, 8000, Observation("waiting", "r1")))
        with journal(self.path) as db:
            for event in events * 2:
                accept(db, self.call, event)
            self.assertEqual(timeline(db, "a", 0), ())
            self.assertEqual(timeline(db, "a", 3), events[:3])
            self.assertEqual(timeline(db, "a"), events)
            self.assertEqual(report_for(db, "a").duration_ms, 5100)
            self.assertEqual(db.execute("SELECT * FROM calls").fetchall(),
                             [("a", "reminder", "mixed", "release-A", "rules-v1", self.call.started_utc, None, None)])
            for call, event in [
                (replace(self.call, agent_release="B"), self.turn),
                (replace(self.call, call_id="b"), self.turn),
                (replace(self.call, call_id="b"), replace(self.turn, call_id="b")),
                (self.call, replace(events[-1], sequence=6, received_ms=8001)),
                (self.call, replace(events[-1], event_id="new", sequence=6, received_ms=7500, occurred_ms=7500)),
            ]:
                with self.assertRaises(ValueError):
                    accept(db, call, event)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM calls").fetchone(), (1,))
            self.assertEqual(timeline(db, "a"), events)

    def test_payload_validation_and_exact_amounts(self):
        self.assertEqual(str(self.fact.amount_for("scheduled")), "945.60")
        self.assertEqual(self.fact.amount_for("balance"), Decimal("845.60"))
        with self.assertRaises(ValueError):
            self.fact.amount_for("paid")
        for changes in ({"valid_until": self.fact.valid_from}, {"currency": "usd"}, {"scheduled": 945.60},
                        {"balance": "NaN"}, {"due_date": "2015-02-30"}, {"loan_id": ""}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.fact, **changes)
        for changes in ({"sequence": True}, {"audio_end_ms": None}, {"audio_end_ms": 4900}, {"turn_id": " "}):
            with self.assertRaises(ValueError):
                replace(self.turn.payload, **changes)
        for changes in ({"received_ms": 4999}, {"kind": "other"}, {"payload": None}, {"sequence": 0}):
            with self.assertRaises(ValueError):
                replace(self.turn, **changes)
        for changes in ({"started_utc": "2015-11-30"}, {"language": "other"}, {"loan_id": "incomplete"}):
            with self.assertRaises(ValueError):
                replace(self.call, **changes)
        with self.assertRaises(ValueError):
            Verification(1, 3000, "ivr", True)
        with self.assertRaises(ValueError):
            Receipt("v", "a", 1, "verification", 0, 0, Verification(True, 1, "ivr", False))
        with self.assertRaises(ValueError):
            Observation("accepted", "")
        for change in ({"version": 2}, {"version": True}, {"payload": {"typo": "value"}}, {"unknown": 1}):
            with self.assertRaises(ValueError):
                Receipt.from_wire({**self.turn.wire(), **change})

    def test_legacy_migration_and_unknown_version(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE events(call_id,sequence,kind,at_ms,speaker,text)")
            db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?)",
                           [("old", 1, "turn", 0, "agent", "Hello"), ("old", 2, "completed", 1, "", "")])
        db.close()
        with journal(self.path) as db:
            self.assertEqual(report_for(db, "old").turns[0].text, "Hello")
            self.assertEqual([e.event_id for e in timeline(db, "old")], ["old/1", "old/2"])
            self.assertEqual(db.execute("SELECT scenario,language FROM calls").fetchone(), ("unknown", "unknown"))
            db.execute("PRAGMA user_version=99")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            with journal(self.path):
                pass
