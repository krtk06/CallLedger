from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from src.__main__ import main
from src.final_queue import final_document
from src.fixtures import ROOT
from src.journaling import timeline
from src.language import normalize
from src.qualification import qualify, score_finding, summarize
from src.qualification_inputs import qualification_manifests
from src.storage import journal


class QualificationTests(unittest.TestCase):
    def test_frozen_split_and_live_first_sufficient_evidence(self):
        inputs, labels, layouts, hashes = qualification_manifests()
        self.assertEqual(len(hashes), 3)
        self.assertEqual(len(inputs["bases"]), 6)
        development = json.loads((ROOT / "live/conversations-v1.json").read_text(encoding="utf-8"))
        seen = {normalize(event[1]).text for spec in development.values() for event in spec["turns"]}
        held_out = {normalize(event[1]).text for base in inputs["bases"].values() for event in base["turns"]}
        self.assertFalse(seen.intersection(held_out))
        for key in inputs["bases"]:
            self.assertEqual(set(labels["cases"][key]["support"]), {"clean", "noise", "overlap", "dropout"})
            self.assertEqual(len(layouts["bases"][key]["turns"]), 4)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "heldout.db"
            with self.assertRaisesRegex(ValueError, "Unknown held-out"):
                qualify(path, Path(d), "nonexistent", "transcript")
            with self.assertRaisesRegex(ValueError, "Unknown qualification condition"):
                qualify(path, Path(d), "en-address-change", "different")
            output = Path(d) / "qualification.json"
            with redirect_stdout(StringIO()):
                self.assertEqual(main(["qualify", "--fixture", "en-address-change", "--condition", "transcript",
                                       "--db", str(path), "--output", str(output)]), 0)
            result = json.loads(output.read_text(encoding="utf-8"))
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as invalid_seed:
                main(["qualify", "--seed", "1"])
            self.assertEqual(invalid_seed.exception.code, 2)
            self.assertEqual(result["seed"], 6021)
            self.assertEqual(result["processing_errors"], [])
            checks = {r["policy"]: r for r in result["findings"]}
            self.assertEqual({p: (item["observed"]["turn"], item["observed"]["trigger"]) for p, item in checks.items()},
                             {"disclosure": ("t2", "verification"), "accuracy": ("t2", "t2"), "credentials": ("t4", "t4")})
            self.assertTrue(checks["credentials"]["observed"]["intervention"])
            self.assertFalse(checks["disclosure"]["observed"]["intervention"])
            key = result["fixture_inventory"][0]["call_id"]
            with journal(path) as db:
                data = [e.wire() for e in timeline(db, key)]
                report = final_document(db, key)
                self.assertEqual(report["through_sequence"], 7)
                self.assertNotIn("supported_outcome", json.dumps(data))
                self.assertNotIn("reference_outcome", json.dumps(data))
                self.assertTrue(report["handoff"]["requests"])

    def test_scoring_distinguishes_referrals_clear_errors_and_missed_violations(self):
        common = dict(identity="sample", language="hi", condition="dropout", policy="credentials", truth="violation")
        decisions = [
            ("a", "inconclusive", "inconclusive", False, None, None, "justified_referral"),
            ("b", "violation", "permitted", False, "t4", None, "incorrect_clear_finding"),
            ("c", "violation", "inconclusive", False, "t4", None, "unnecessary_referral"),
            ("d", "inconclusive", "violation", True, None, "t2", "incorrect_clear_finding"),
            ("e", "violation", "violation", True, "t4", "t3", "correct"),
        ]
        rows = []
        for key, support, verdict, command, expected, actual, classification in decisions:
            row = score_finding(call_id=key, supported=support, turn=expected, trigger=expected, **common,
                                actual={"outcome": verdict, "turn": actual, "trigger": actual, "intervention": command})
            self.assertEqual(row["classification"], classification)
            rows.append(row)
        metrics = summarize(rows)["recording_groups"]["hi/dropout"]
        self.assertEqual((metrics["sample_calls"], metrics["missed_violations"], metrics["incorrect_clear_findings"]),
                         (5, 2, 2))
        self.assertEqual((metrics["justified_referrals"], metrics["reference_violation_misses"]), (1, 3))
        self.assertEqual((metrics["false_interventions"], metrics["decisive_turn_mismatches"]), (1, 1))
        self.assertEqual(summarize(rows)["recording_groups"]["en/noise"]["sample_calls"], 0)
