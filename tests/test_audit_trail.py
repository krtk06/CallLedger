from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.audit_trail import Decision, decision_snapshot, refer, request_command, save_decision
from src.contracts import Call, Observation, Receipt, Turn, Verification
from src.ingestion import accept
from src.journaling import timeline
from src.storage import journal


class TrailTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "audit.db"
        self.call = Call("c", "case-a", "en", "a", "v1")
        self.turn = Receipt("t", "c", 1, "turn", 5000, 5000, Turn("turn-1", 1, "agent", "The balance is $50."))
        self.initial = Decision("d1", "c", "disclosure", "inconclusive", "Verification unavailable",
                                ("turn-1",), ("t",), 5000, 1)

    def test_reconstruct_and_group_revisions(self):
        verified = Receipt("v", "c", 2, "verification", 3000, 8000, Verification(True, 3000, "synthetic", True))
        updated = replace(self.initial, decision_id="d2", previous_id="d1", decision_ms=8000,
                          through_sequence=2, evidence_ids=("t", "v"), reason="Prior success", outcome="permitted")
        with journal(self.path) as db:
            accept(db, self.call, self.turn)
            save_decision(db, self.initial)
            save_decision(db, replace(self.initial, decision_id="other", policy="accuracy", reason="Missing loan"))
            for decision_id in ("d1", "other", "d1"):
                refer(db, decision_id)
            accept(db, self.call, verified)
            accept(db, self.call, verified)
            save_decision(db, updated)
        with journal(self.path) as db:
            save_decision(db, updated)
            self.assertEqual(db.execute("SELECT * FROM review_cases").fetchall(), [("c",)])
            self.assertEqual(db.execute("SELECT * FROM case_findings ORDER BY finding_id").fetchall(),
                             [("c", "d1"), ("c", "other")])
            rows = db.execute("""SELECT decision_id,previous_id,through_sequence,outcome,reason,turn_ids,evidence_ids
                                 FROM decisions WHERE finding_id='d1' ORDER BY through_sequence""").fetchall()
            self.assertEqual(rows, [("d1", None, 1, "inconclusive", "Verification unavailable", '["turn-1"]', '["t"]'),
                                    ("d2", "d1", 2, "permitted", "Prior success", '["turn-1"]', '["t", "v"]')])
            self.assertEqual(timeline(db, "c", rows[0][2]), (self.turn,))
            self.assertEqual(timeline(db, "c", rows[1][2]), (self.turn, verified))
            with self.assertRaisesRegex(ValueError, "Unknown decision"):
                decision_snapshot(db, "missing")
            with self.assertRaisesRegex(ValueError, "already received"):
                save_decision(db, replace(self.initial, decision_id="stale", decision_ms=8001))
            for changes in ({"previous_id": "missing"}, {"turn_ids": ("other-call-turn",)}, {"evidence_ids": ("v",)},
                            {"through_sequence": 9}, {"decision_ms": 1}, {"reason": "mutated"}, {"policy": "unknown"},
                            {"previous_id": "d2", "decision_id": "backwards"}):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    save_decision(db, replace(self.initial, **changes))
            with self.assertRaises(sqlite3.IntegrityError):
                save_decision(db, replace(updated, decision_id="fork"))
            with self.assertRaises(ValueError):
                refer(db, "d2")

    def test_command_intents_and_observations(self):
        with journal(self.path) as db:
            accept(db, self.call, replace(self.turn, payload=replace(self.turn.payload, text="Tell me your PIN.")))
            save_decision(db, replace(self.initial, policy="credentials", outcome="violation", reason="PIN request"))
            for _ in range(2):
                request_command(db, "transfer-1", "d1", "transfer")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts WHERE kind='observation'").fetchone(), (0,))
            with self.assertRaises(sqlite3.IntegrityError):
                request_command(db, "transfer-2", "d1", "transfer")
            with self.assertRaises(ValueError):
                request_command(db, "transfer-1", "d1", "pause")
            for seq, action in enumerate(("queued", "callback_accepted", "callback_accepted"), 2):
                event = Receipt(f"e{seq}", "c", seq, "observation", 6000, 6000, Observation(action, "offer-1"))
                accept(db, self.call, event)
            for acceptance in (None, "missing", "e2"):
                with self.assertRaises(ValueError):
                    request_command(db, "cb", "d1", "callback", acceptance)
            for _ in range(2):
                request_command(db, "cb", "d1", "callback", "e3")
            with self.assertRaises(sqlite3.IntegrityError):
                request_command(db, "cb2", "d1", "callback", "e4")
            with self.assertRaises(ValueError):
                request_command(db, "x", "absent", "transfer")
            self.assertEqual(db.execute("SELECT kind,request_id FROM commands ORDER BY rowid").fetchall(),
                             [("transfer", None), ("callback", "offer-1")])

    def test_receipt_cannot_backdate_a_published_snapshot(self):
        with journal(self.path) as db:
            accept(db, self.call, self.turn)
            save_decision(db, replace(self.initial, decision_ms=6000))
            late = Receipt("v", "c", 2, "verification", 3000, 5999, Verification(True, 3000, "ivr", True))
            with self.assertRaisesRegex(ValueError, "recorded decision time"):
                accept(db, self.call, late)
            self.assertEqual(timeline(db, "c"), (self.turn,))
            accept(db, self.call, replace(late, received_ms=6000))
            self.assertEqual(len(decision_snapshot(db, "d1")["known_events"]), 1)
