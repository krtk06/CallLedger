from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.contracts import Receipt, Verification
from src.fixtures import scenario
from src.ingestion import accept
from src.journaling import timeline
from src.live import RULE_VERSION, live_feed
from src.live_evaluation import evaluate_live
from src.live_samples import conversation
from src.storage import journal


class LiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "audit.db"

    def test_qualifying_receipt_is_atomic_and_idempotent(self):
        live = conversation("mixed-request", 42)
        first, second, end = live.events
        with journal(self.path) as db:
            self.assertIsNone(live_feed(db, "unknown"))
            accept(db, live.call, first)
            flag, = live_feed(db, live.call.call_id)["alerts"]
            with patch("src.live.request_command", side_effect=RuntimeError("writer interrupted")):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    accept(db, live.call, second)
            self.assertEqual(timeline(db, live.call.call_id), (first,))
            self.assertEqual(live_feed(db, live.call.call_id)["alerts"], [flag])
        with journal(self.path) as db:
            accept(db, live.call, second)
            feed = live_feed(db, live.call.call_id)
            self.assertFalse(feed["completed"])
            self.assertEqual([a["outcome"] for a in feed["alerts"]], ["flagged", "violation"])
            escalation = feed["alerts"][1]
            self.assertEqual(escalation["previous_id"], flag["alert_id"])
            self.assertEqual(escalation["cause_event"], second.event_id)
            self.assertEqual(escalation["evidence_ids"], [first.event_id, second.event_id])
            self.assertEqual(feed["commands"], [dict(kind=k, decision_id=escalation["alert_id"]) for k in ("pause", "transfer")])
            for event in (first, second, first):
                accept(db, live.call, event)
            self.assertEqual(live_feed(db, live.call.call_id), feed)
            accept(db, live.call, end)
            self.assertEqual(live_feed(db, live.call.call_id)["alerts"], feed["alerts"])

    def test_delayed_evidence_revises_only_affected_findings(self):
        fixture = scenario("b", "delayed", "delayed", audit_version=RULE_VERSION)
        with journal(self.path) as db:
            for event in fixture.events:
                accept(db, fixture.call, event)
                alerts = live_feed(db, fixture.call.call_id)["alerts"]
                if event.kind == "turn" and event.payload.turn_id == "t3":
                    self.assertEqual([(a["policy"], a["outcome"]) for a in alerts],
                                     [("disclosure", "flagged"), ("accuracy", "flagged")])
                elif event.kind == "verification":
                    self.assertEqual(alerts[-1]["outcome"], "permitted")
                    self.assertEqual(alerts[-1]["evidence_ids"][-1], event.event_id)
                elif event.kind == "loan":
                    self.assertEqual(alerts[-1]["previous_id"], alerts[1]["alert_id"])
                    self.assertIn("2015-12-02, record 2015-12-01", alerts[-1]["reason"])
                    self.assertEqual(alerts[-1]["trigger_event"], event.event_id)
                    self.assertEqual(alerts[-1]["cause_event"], fixture.call.call_id + "/quote")
            self.assertEqual(len(alerts), 4)
            self.assertEqual(live_feed(db, fixture.call.call_id)["commands"], [])
            self.assertTrue(live_feed(db, fixture.call.call_id)["completed"])

    def test_only_first_disclosure_and_ambiguous_installment(self):
        replay = scenario("a", "absent", "on-time", audit_version=RULE_VERSION)
        with journal(self.path) as db:
            for event in replay.events[:-1]:
                accept(db, replay.call, event)
            quote = replay.events[-2]
            other = replace(quote, sequence=quote.sequence+1, event_id="second-quote",
                            payload=replace(quote.payload, sequence=4, turn_id="t4"))
            accept(db, replay.call, other)
            loan = next(e for e in replay.events if e.kind == "loan")
            accept(db, replay.call, replace(loan, sequence=other.sequence+1, received_ms=8000, event_id="overlap"))
            feed = live_feed(db, replay.call.call_id)
            self.assertEqual([a["policy"] for a in feed["alerts"]], ["disclosure", "accuracy", "accuracy"])
            self.assertIn("Multiple", feed["alerts"][-1]["reason"])
            self.assertEqual(feed["commands"], [])

    def test_acceptance_scores_and_failure_visibility(self):
        with journal(self.path) as db:
            result = evaluate_live(db, 42)
            self.assertEqual(result["failures"], [])
            self.assertEqual({k: v["calls"] for k, v in result["by_language"].items()}, {"en": 11, "hi": 6, "mixed": 10})
            self.assertTrue(all(g["missed_violations"] == g["false_interventions"] == 0 for g in result["by_language"].values()))
        with self.assertRaises(ValueError):
            conversation("missing", None)
