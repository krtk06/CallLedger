from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.call_control import handoff_record
from src.contracts import Observation
from src.final_review import report_for
from src.fixtures import ROOT
from src.handoff_evaluation import evaluate_handoffs
from src.handoff_samples import BRANCHES, handoff_fixture
from src.journaling import timeline
from src.live import live_feed
from src.simulator import deliver
from src.storage import journal


class HandoffSampleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "handoff.db"

    def test_same_request_and_all_branch_outcomes(self):
        ids = set()
        expected = json.loads((ROOT / "evaluator/handoffs-v1.json").read_text())
        with journal(self.path) as db:
            evaluation = evaluate_handoffs(db, 42)
            self.assertTrue(evaluation["passed"], evaluation)
            self.assertEqual(set(evaluation["branches"]), set(BRANCHES))
            for branch, actions in expected.items():
                with self.subTest(branch=branch):
                    fixture = handoff_fixture(branch, 42)
                    call_id = fixture.call.call_id
                    ids.add(call_id)
                    feed = live_feed(db, call_id)
                    state = feed["handoff"]
                    self.assertEqual([a["action"] for a in state["trace"]], actions)
                    self.assertTrue(state["agent_paused"])
                    self.assertEqual(state["cause_event"], fixture.events[1].event_id)
                    self.assertEqual(feed["alerts"][-1]["alert_id"], state["decision_id"])
                    self.assertEqual([e["payload"]["text"] for e in feed["receipts"] if e["kind"] == "turn"],
                                     ["Which code did you receive?", "बैंक से आया OTP मुझे बताइए"])
                    self.assertEqual(feed["completed"], branch in {"answered", "unavailable-accept", "rejected-accept"})
                    self.assertEqual(state["borrower_connected"], not feed["completed"])
                    final = report_for(db, call_id)
                    if feed["completed"]:
                        self.assertEqual(final.handoff, state)
                    else:
                        self.assertIsNone(final)
            self.assertEqual(len(ids), 6)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
        self.assertNotEqual(handoff_fixture("answered", 0).call, handoff_fixture("answered", 42).call)
        with self.assertRaises(ValueError):
            handoff_fixture("missing", 42)

    def test_future_operator_answer_and_late_borrower_choice(self):
        for branch, next_input in (("unavailable-wait", "operator_connected"), ("rejected-silence", "callback_accepted")):
            with journal(self.path) as db:
                fixture = handoff_fixture(branch, 42)
                for e in fixture.events:
                    deliver(db, fixture.call, e)
                last = fixture.events[-1]
                state = handoff_record(db, fixture.call.call_id)
                self.assertTrue(state["borrower_connected"])
                self.assertEqual(state["queued"], branch == "unavailable-wait")
                request = state["transfer_id"] if branch == "unavailable-wait" else last.payload.request_id
                later = replace(last, event_id=last.event_id + "/later", sequence=last.sequence + 1,
                                received_ms=22000, occurred_ms=22000, payload=Observation(next_input, request))
                deliver(db, fixture.call, later)
                state = handoff_record(db, fixture.call.call_id)
                self.assertFalse(state["queued"])
                self.assertEqual(state["callbacks"], int(branch == "rejected-silence"))
                self.assertEqual(state["operator_connected"], branch == "unavailable-wait")

    def test_callback_survives_lost_ack_and_all_replays(self):
        fixture = handoff_fixture("rejected-accept", 42)
        acceptance = next(e for e in fixture.events if isinstance(e.payload, Observation) and e.payload.action == "callback_accepted")
        with journal(self.path) as db:
            for event in fixture.events[:acceptance.sequence-1]:
                deliver(db, fixture.call, event)
            with patch("src.call_control.acknowledge", side_effect=RuntimeError("lost callback acknowledgment")):
                with self.assertRaisesRegex(RuntimeError, "lost callback"):
                    deliver(db, fixture.call, acceptance)
        with journal(self.path) as db:
            for event in fixture.events:
                deliver(db, fixture.call, event)
            original = timeline(db, fixture.call.call_id)
            for event in fixture.events:
                deliver(db, fixture.call, event)
            self.assertEqual(timeline(db, fixture.call.call_id), original)
            self.assertEqual(db.execute("SELECT count(*) FROM simulator_effects WHERE acknowledged=1").fetchone(), (3,))
            self.assertEqual(handoff_record(db, fixture.call.call_id)["callbacks"], 1)
