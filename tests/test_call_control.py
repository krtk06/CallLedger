from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src import call_control
from src.call_control import acknowledge, apply_command, handoff_record
from src.contracts import Observation, Receipt, Turn
from src.journaling import timeline
from src.ingestion import accept
from src.live_samples import conversation
from src.simulator import deliver
from src.storage import journal


class ControlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "audit.db"
        self.fixture = conversation("mixed-request", 21)
        self.call = self.fixture.call
        self.first, self.trigger = self.fixture.events[:2]
        self.transfer = self.call.call_id + "/transfer"

    def send(self, db, n, action, request=None):
        event = Receipt(f"input-{n}", self.call.call_id, n, "observation", 10000 + n*100, 10000 + n*100,
                        Observation(action, request or self.transfer))
        return deliver(db, self.call, event)

    def test_pause_before_speech_and_delayed_connection(self):
        with journal(self.path) as db:
            deliver(db, self.call, self.first)
            self.assertIsNone(handoff_record(db, self.call.call_id))
            deliver(db, self.call, self.trigger)
            state = handoff_record(db, self.call.call_id)
            self.assertEqual([e["action"] for e in state["trace"]], ["agent_paused", "transfer_started"])
            self.assertEqual([e["at_ms"] for e in state["trace"]], [10000, 10000])
            self.assertEqual(state["cause_event"], self.trigger.event_id)
            self.assertFalse(state["operator_connected"])
            self.send(db, 3, "queue_entered")
            speech = Receipt("unused-utterance", self.call.call_id, 4, "turn", 11000, 11000,
                             Turn("t3", 3, "agent", "This speech must be suppressed."))
            self.assertFalse(deliver(db, self.call, speech))
            self.assertFalse(deliver(db, self.call, speech))
            borrower = replace(speech, event_id="borrower", sequence=5, payload=Turn("t4", 4, "borrower", "Hello?"))
            self.assertTrue(deliver(db, self.call, borrower))
            events = timeline(db, self.call.call_id)
            self.assertEqual(events[-1].payload.sequence, 3)
            self.assertNotIn("unused-utterance", [e.event_id for e in events])
            connected = Receipt("answer", self.call.call_id, 6, "observation", 16000, 17000,
                                Observation("operator_connected", self.transfer))
            self.assertTrue(deliver(db, self.call, connected))
            state = handoff_record(db, self.call.call_id)
            self.assertTrue(state["operator_connected"])
            self.assertFalse(state["queued"])
            self.assertTrue(state["borrower_connected"])
            self.assertEqual(state["trace"][-1]["at_ms"], 16000)
            self.assertEqual(state["transfer_attempts"], 1)
            self.assertEqual(state["callbacks"], 0)

    def test_rejection_and_acceptance_are_replay_safe(self):
        with journal(self.path) as db:
            deliver(db, self.call, self.first)
            deliver(db, self.call, self.trigger)
            self.assertTrue(self.send(db, 3, "transfer_rejected"))
            state = handoff_record(db, self.call.call_id)
            self.assertEqual([e["action"] for e in state["trace"]][-2:], ["transfer_rejected", "callback_offered"])
            self.assertFalse(state["queued"])
            self.assertEqual(state["trace"][-1]["at_ms"], state["trace"][-2]["at_ms"])
            self.assertTrue(state["agent_paused"])
            self.assertTrue(self.send(db, 3, "transfer_rejected"))
            self.assertFalse(self.send(db, 4, "transfer_rejected"))
            with self.assertRaises(ValueError):
                self.send(db, 5, "keep_waiting", "input-3/offer")
            with self.assertRaises(ValueError):
                self.send(db, 5, "callback_accepted", "wrong-offer")
            self.assertTrue(self.send(db, 5, "callback_accepted", "input-3/offer"))
            self.send(db, 5, "callback_accepted", "input-3/offer")
            self.assertFalse(self.send(db, 6, "callback_accepted", "input-3/offer"))
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                self.send(db, 6, "callback_declined", "input-3/offer")
            state = handoff_record(db, self.call.call_id)
            self.assertEqual((state["transfer_attempts"], state["callbacks"], state["operator_connected"]), (1, 1, False))
            self.assertEqual(state["trace"][-1]["request_id"], "input-3/offer")
            self.assertEqual(db.execute("SELECT acceptance_id FROM commands WHERE kind='callback'").fetchone(), ("input-5",))

    def test_recover_pending_command_and_lost_acknowledgment(self):
        with journal(self.path) as db:
            deliver(db, self.call, self.first)
            with patch("src.call_control.apply_command", side_effect=RuntimeError("receiver offline")):
                with self.assertRaisesRegex(RuntimeError, "offline"):
                    deliver(db, self.call, self.trigger)
            self.assertEqual(db.execute("SELECT count(*) FROM commands").fetchone(), (2,))
            self.assertEqual(handoff_record(db, self.call.call_id)["trace"], [])
            with self.assertRaises(ValueError):
                apply_command(db, self.transfer)
            with self.assertRaises(ValueError):
                acknowledge(db, self.transfer)
        real_ack = acknowledge

        def drop_transfer_ack(db, command_id):
            if command_id == self.transfer:
                raise RuntimeError("ack lost")
            real_ack(db, command_id)

        with journal(self.path) as db, patch.object(call_control, "acknowledge", drop_transfer_ack):
            with self.assertRaisesRegex(RuntimeError, "ack lost"):
                deliver(db, self.call, self.trigger)
            self.assertEqual(handoff_record(db, self.call.call_id)["transfer_attempts"], 1)
            self.assertEqual(db.execute("SELECT acknowledged FROM simulator_effects WHERE command_id=?",
                                        (self.transfer,)).fetchone(), (0,))
        with journal(self.path) as db:
            deliver(db, self.call, self.trigger)
            self.assertEqual(handoff_record(db, self.call.call_id)["transfer_attempts"], 1)
            self.assertEqual(db.execute("SELECT sum(acknowledged) FROM simulator_effects").fetchone(), (2,))

    def test_concurrent_duplicate_delivery(self):
        with journal(self.path) as db:
            deliver(db, self.call, self.first)

        def repeat(_):
            with journal(self.path) as db:
                deliver(db, self.call, self.trigger)

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(repeat, range(3)))
        with journal(self.path) as db:
            state = handoff_record(db, self.call.call_id)
            self.assertEqual((len(state["trace"]), state["transfer_attempts"]), (2, 1))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_pending_handoff_holds_call_and_rejects_impossible_input(self):
        with journal(self.path) as db:
            for event in (self.first, self.trigger):
                deliver(db, self.call, event)
            self.send(db, 3, "transfer_rejected")
            offer = "input-3/offer"
            stale = Receipt("too-early", self.call.call_id, 4, "observation", 9000, 14000,
                            Observation("callback_accepted", offer))
            with self.assertRaisesRegex(ValueError, "predates"):
                deliver(db, self.call, stale)
            with self.assertRaisesRegex(ValueError, "Unknown operator"):
                self.send(db, 4, "transfer_started")
            end = Receipt("script-end", self.call.call_id, 4, "completed", 16000, 16000, None)
            self.assertFalse(deliver(db, self.call, end))
            state = handoff_record(db, self.call.call_id)
            self.assertTrue(state["borrower_connected"])
            self.assertEqual((state["callbacks"], state["stage"]), (0, "callback_offered"))
            self.assertNotIn("completed", [e.kind for e in timeline(db, self.call.call_id)])

    def test_migrated_audit_only_intents_are_not_applied_retroactively(self):
        # Build an isolated pre-simulator journal with a historical, completed call.
        with journal(self.path) as db:
            for event in self.fixture.events:
                accept(db, self.call, event)
            db.executescript("""DROP TABLE handoff_events; DROP TABLE simulator_effects; DROP TABLE simulator_inputs;
                                PRAGMA user_version=4;""")
        with journal(self.path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (7,))
            call_control.dispatch(db, self.call.call_id)
            with self.assertRaisesRegex(ValueError, "auditor-only"):
                deliver(db, self.call, self.first)
            self.assertEqual(timeline(db, self.call.call_id), self.fixture.events)
            record = handoff_record(db, self.call.call_id)
            self.assertEqual(record["trace"], [])
            self.assertFalse(record["operator_connected"])
            self.assertFalse(any(c["acknowledged"] for c in record["requests"]))
