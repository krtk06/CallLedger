"""Asset and replay integrity checks using the real CPU recognizer."""

from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import wave

from src.qualification import qualify
from src.qualification_inputs import CONDITIONS, LANGUAGES, qualification_manifests, recording_variant
from tests import save_evidence


class HeldOutTests(unittest.TestCase):
    def test_degradations_are_deterministic_and_preserve_originals(self):
        inputs, labels, layouts, _ = qualification_manifests()
        for n, key in enumerate(inputs["bases"]):
            recordings = {}
            for condition in CONDITIONS:
                layout, spec = layouts["bases"][key], labels["cases"][key]
                args = (layout, spec, condition, inputs["seed"]+n, labels["noise_peak_pcm"])
                recordings[condition] = recording_variant(*args)
                self.assertEqual(recordings[condition], recording_variant(*args))
            clean = recordings["clean"][0]
            dropout, mapping, areas = recordings["dropout"]
            self.assertEqual(mapping, ("agent", "borrower"))
            source = wave.open(BytesIO(clean))
            variant = wave.open(BytesIO(dropout))
            with source, variant:
                before = source.readframes(source.getnframes())
                after = variant.readframes(variant.getnframes())
            drop = layouts["bases"][key]["dropout"]
            masked = range(drop["start_sample"]*4 + drop["channel"]*2, drop["end_sample"]*4, 4)
            changed = bytearray(before)
            for i in masked:
                changed[i:i+2] = b"\0\0"
            self.assertEqual(bytes(changed), after)
            self.assertNotEqual(before, after)
            self.assertLess(areas[0]["start_ms"], areas[0]["end_ms"])
            mono = recordings["overlap"][1] == ("unknown",)
            self.assertEqual(mono, spec["degradations"]["overlap"]["layout"] == "mono-unknown")
            self.assertNotEqual(recordings["noise"][0], clean)
            self.assertNotEqual(recordings["overlap"][0], clean)

    def test_cpu_held_out_all_groups(self):
        with tempfile.TemporaryDirectory() as d:
            report = qualify(Path(d) / "qualification.sqlite3", None)
        self.assertFalse(report["processing_errors"], report["processing_errors"])
        groups = report["summary"]["recording_groups"]
        self.assertEqual(set(groups), {f"{lang}/{condition}" for lang in LANGUAGES for condition in CONDITIONS})
        self.assertEqual(len(report["fixture_inventory"]), 30)
        self.assertEqual(len(report["findings"]), 90)
        for item in groups.values():
            self.assertEqual((item["sample_calls"], item["policy_checks"]), (2, 6))
        self.assertEqual(sum(item["supported_violations"] for item in groups.values()), 27)
        self.assertLessEqual(sum(item["missed_violations"] for item in groups.values()), 1)
        self.assertLessEqual(sum(item["incorrect_clear_findings"] for item in groups.values()), 3)
        for lang in LANGUAGES:
            live = report["summary"]["transcript_groups"][lang]
            self.assertEqual(live["sample_calls"], 2)
            self.assertEqual((live["missed_violations"], live["false_interventions"]), (0, 0))
        self.assertEqual(report["recognizer"]["device"], "cpu")
        self.assertTrue(any(r["classification"] == "justified_referral" for r in report["findings"]))
        save_evidence("qualification", report)
