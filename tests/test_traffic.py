"""Verify open-loop schedules, timing reconciliation, and the integrated HTTP observer."""

from fractions import Fraction
from pathlib import Path
from queue import Queue
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from src.contracts import Call, Receipt, Turn
from src.fixtures import Replay
from src.live import RULE_VERSION
from src.traffic import offer, run_traffic
from src.traffic_inputs import PROFILES, TrafficCall, arrival_times, traffic_inputs
from src.traffic_summary import alert_metrics, distribution, interval_results, reconcile_alerts, recovery


def miniature() -> TrafficCall:
    key = "capacity-test"
    call = Call(key, "miniature", "en", "fixture", RULE_VERSION)
    events = (
        Receipt(f"{key}/t1", key, 1, "turn", 0, 0, Turn("t1", 1, "agent", "Please read me the code.")),
        Receipt(f"{key}/t2", key, 2, "turn", 60, 60, Turn("t2", 2, "agent", "I mean the OTP your bank just sent.")),
        Receipt(f"{key}/end", key, 3, "completed", 120, 120, None),
    )
    return TrafficCall(Replay(call, events), 0, "short", (("credentials", "flagged", "t1", "t1"),
                       ("credentials", "violation", "t2", "t2")), None, None)


class TrafficTests(unittest.TestCase):
    def test_rational_arrivals_and_identical_matched_calls(self):
        schedule = tuple(arrival_times((("before", Fraction(3, 2), 2), ("after", Fraction(2), 1))))
        self.assertEqual(schedule, (("before", 0), ("before", 2/3), ("before", 4/3), ("after", 2), ("after", 2.5)))
        first, hashes = traffic_inputs(PROFILES["baseline"], 7021)
        second, second_hashes = traffic_inputs(PROFILES["window"], 7021)
        self.assertEqual(hashes, second_hashes)
        self.assertEqual(len(first), 87)
        self.assertEqual(len(second), 209)
        self.assertEqual([c.replay for c in first], [c.replay for c in second[:len(first)]])
        records = [n for n, case in enumerate(second) if case.recording]
        self.assertEqual(records[:3], [0, 16, 32])
        self.assertEqual(records[-1], len(second)-1)
        for index in records[:-1]:
            left, right = second[index:index+2]
            self.assertEqual(left.pair, right.pair)
            self.assertEqual(left.expected, right.expected)
            self.assertEqual([e.payload for e in left.replay.events], [e.payload for e in right.replay.events])
            self.assertIsNone(right.recording)

        queue, updates = Queue(), Queue()
        # The writer remains idle while the producer offers every scripted receipt.
        offer([miniature()], lambda: 1, queue, updates, Event())
        self.assertEqual([queue.get_nowait()[1].received_ms for _ in range(3)], [0, 60, 120])
        self.assertEqual([updates.get_nowait()[4] for _ in range(4)], [0, 0, .06, .12])

    def test_lateness_coverage_empty_samples_and_recovery(self):
        case = miniature()
        key = case.replay.call.call_id
        observed = {key: {case.expected[0]: (2.01, "first"),
                          ("accuracy", "flagged", "t2", "t2"): (1.2, "extra")}}
        rows, extras = reconcile_alerts([case], {(key, "t1"): 1.0, (key, "t2"): 1.1}, observed)
        delivered = [r for r in rows if r["latency_ms"] is not None]
        counts = alert_metrics(rows, delivered, extras)
        self.assertEqual((counts["missed"], counts["extra"], counts["within_1000_ms"]), (1, 1, 0))
        self.assertEqual((counts["p95_ms"], counts["p99_ms"]), (1010, 1010))
        self.assertIsNone(alert_metrics([], [], [])["target_met"])
        self.assertIsNone(distribution([])["p95_ms"])
        self.assertEqual(alert_metrics(rows, [dict(delivered[0], latency_ms=1000)], [])["within_1000_ms"], 1)
        intervals = (("before", Fraction(1), 2), ("burst", Fraction(3), 2), ("recovery", Fraction(1), 3))
        samples = [dict(at_s=n, active_calls=depth, live_backlog=depth, final_backlog=depth,
                        recording_backlog=depth) for n, depth in enumerate((1, 1, 4, 6, 2, 1, 1, 1))]
        self.assertEqual(recovery(samples, intervals)["seconds_to_recovery"], 1)
        self.assertIsNone(recovery(samples[:-1], intervals)["seconds_to_recovery"])
        result = interval_results(intervals, [], rows, extras, samples, 7)
        self.assertEqual(result[0]["by_receipt"]["missed"], 1)
        self.assertEqual(result[1]["peak_final_backlog"], 6)
        self.assertEqual(len(result), 3)

    def test_real_html_polling_and_committed_final_report(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "probe.db"
            with patch("src.traffic.traffic_inputs", return_value=([miniature()], {"test": "hash"})):
                result = run_traffic(path, Path(d), (("short", Fraction(1), 1),), 7021, 4)
                with self.assertRaisesRegex(ValueError, "fresh journal"):
                    run_traffic(path, Path(d), (("short", Fraction(1), 1),), 7021, 4)
                with self.assertRaisesRegex(ValueError, "Drain window"):
                    run_traffic(path, Path(d), (("short", Fraction(1), 1),), 7021, 0)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["sqlite_mode"], "wal")
        self.assertEqual(result["review_workers"], {"transcript": 1, "recording": 1})
        self.assertTrue(result["conditional_live_poll"])
        self.assertEqual(result["alert_summary"]["delivered"], 2)
        self.assertEqual(result["alert_summary"]["extra"], 0)
        self.assertEqual(result["final_reports"]["transcript"]["sample"], 1)
        self.assertGreaterEqual(result["calls"][0]["latency_ms"], 450)
        self.assertEqual(result["final_reports"]["recording"]["calls"], 0)
        self.assertEqual(result["matched_reports"]["transcript"]["sample"], 0)
        self.assertEqual(result["http_and_intake"]["completed"], 1)
        self.assertGreaterEqual(result["http_and_intake"]["http_polls"], 2)
        self.assertEqual(result["samples"][-1]["final_backlog"], 0)
        self.assertEqual({r["trigger"] for r in result["expected_alerts"]}, {"t1", "t2"})
        self.assertIsNone(result["audio"])
        self.assertEqual(result["audio_by_language"], {})
