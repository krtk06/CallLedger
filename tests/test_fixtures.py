from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from src.fixtures import DELIVERY, ROOT, installment_evidence, scenario
from src.ingestion import accept
from src.storage import journal


class FixtureTests(unittest.TestCase):
    def test_source_snapshot_and_isolated_transcripts(self):
        snapshot = json.loads((ROOT / "sources/fineract-schedule-v1.json").read_text())
        self.assertEqual([p["period"] for p in snapshot["periods"]], list(range(1, 13)))
        first = snapshot["periods"][0]
        self.assertEqual((snapshot["currency"], first["fromDate"], first["dueDate"], first["totalDueForPeriod"],
                          first["totalPaidForPeriod"], first["totalOutstandingForPeriod"]),
                         ("USD", [2015, 11, 1], [2015, 12, 1], "945.60", "0.00", "945.60"))
        normal = scenario("a", "on-time", "on-time")
        self.assertEqual(normal, scenario("a", "on-time", "on-time", 42))
        self.assertNotEqual(normal.call.call_id, scenario("a", "on-time", "on-time", 0).call.call_id)
        transcript = [e.payload for e in normal.events if e.kind == "turn"]
        real_read = Path.read_text

        def guard(path, *args, **kwargs):
            self.assertNotIn("evaluator", path.parts)
            return real_read(path, *args, **kwargs)

        with patch.object(Path, "read_text", guard):
            ids = set()
            for v in DELIVERY:
                for loan in DELIVERY:
                    replay = scenario("a", v, loan)
                    ids.add(replay.call.call_id)
                    self.assertEqual([e.payload for e in replay.events if e.kind == "turn"], transcript)
                    self.assertEqual([e.received_ms for e in replay.events if e.kind == "loan"],
                                     {"on-time": [2000], "delayed": [8000], "absent": []}[loan])
                    self.assertEqual([e.received_ms for e in replay.events if e.kind == "verification"],
                                     {"on-time": [3000], "delayed": [8000], "absent": []}[v])
                    self.assertNotIn("expected", json.dumps([e.wire() for e in replay.events]))
            self.assertEqual(len(ids), 9)
        paired = [next(e.payload.text for e in scenario(k, "absent", "absent").events
                       if e.kind == "turn" and e.payload.turn_id == "t3") for k in ("a", "b", "c")]
        self.assertEqual(paired[1], paired[0].replace("December 1", "December 2"))
        self.assertEqual(paired[2], paired[0].replace("945.60", "946.60"))
        with self.assertRaises(ValueError):
            scenario("unknown", "absent", "absent")

    def test_receipt_and_effective_date_filter(self):
        replay = scenario("d", "delayed", "delayed")
        with tempfile.TemporaryDirectory() as directory, journal(Path(directory) / "audit.db") as db:
            for event in replay.events:
                accept(db, replay.call, event)
            call_id = replay.call.call_id
            quote = next(e for e in replay.events if e.kind == "turn" and e.payload.turn_id == "t3")
            record = next(e for e in replay.events if e.kind == "loan")
            self.assertEqual(installment_evidence(db, call_id, "t3", quote.sequence), ())
            self.assertEqual(installment_evidence(db, call_id, "t3", record.sequence - 1), ())
            self.assertEqual(installment_evidence(db, call_id, "t3", record.sequence), (record,))
            with self.assertRaises(ValueError):
                installment_evidence(db, call_id, "t3", 1)
            candidates = [record]
            for index, change in enumerate(({"valid_until": "2015-11-30"}, {"valid_from": "2015-12-01"},
                                           {"installment_id": "2"}, {"loan_id": "X"}, {"valid_from": "2015-11-30"}), 1):
                event = replace(record, event_id=f"alt-{index}", sequence=len(replay.events) + index,
                                received_ms=12000, payload=replace(record.payload, **change))
                accept(db, replay.call, event)
                if index == 5:
                    candidates.append(event)
            self.assertEqual(installment_evidence(db, call_id, "t3", event.sequence), tuple(candidates))
