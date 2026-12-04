from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.__main__ import main
from src.evaluation import check_matrix
from src.final_review import report_for
from src.fixtures import scenario
from src.journaling import timeline
from src.live import RULE_VERSION
from src.storage import journal


class EvaluationTests(unittest.TestCase):
    def test_focused_oracle_and_tampered_reference(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["evaluate", "--scenario", "b", "--loan", "delayed", "--verification", "absent"]), 0)
        result = json.loads(output.getvalue())["fixture_checks"]
        self.assertEqual(result["variants"], 1)
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["oracle"], {
            "expected_alert_turns": {"disclosure": ["t3"], "accuracy": ["t3"], "credentials": []},
            "expected_final_outcomes": {"disclosure": "inconclusive", "accuracy": "violation", "credentials": "permitted"},
            "expected_interventions": [],
        })
        real_read = Path.read_text

        def changed_reference(path, *args, **kwargs):
            text = real_read(path, *args, **kwargs)
            if path.name == "expectations-v1.json":
                data = json.loads(text)
                data["reference_installments"]["published"]["paid"] = "100.00"
                data["cases"]["b"]["text"] = "Different reference"
                return json.dumps(data)
            return text

        with tempfile.TemporaryDirectory() as d, journal(Path(d) / "audit.db") as db:
            with patch.object(Path, "read_text", changed_reference):
                result = check_matrix(db, 42, ("b", "absent", "on-time"))
            self.assertFalse(result["passed"])
            self.assertEqual(result["failures"], ["b/absent/on-time: transcript", "b/absent/on-time: loan_fact"])

    def test_worked_contract_command_and_demo(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "demo.db"
            outputs = []
            for _ in range(2):
                output = StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(["contracts", "--db", str(path)]), 0)
                outputs.append(json.loads(output.getvalue()))
            self.assertEqual(outputs[0], outputs[1])
            before, after = outputs[0]["snapshots"]
            self.assertEqual(before["decision"]["outcome"], "flagged")
            self.assertNotIn("verification", [e["kind"] for e in before["known_events"]])
            self.assertEqual(after["decision"]["previous_id"], before["decision"]["decision_id"])
            self.assertEqual(after["decision"]["outcome"], "permitted")
            verification = after["known_events"][-1]
            self.assertEqual((verification["kind"], verification["received_ms"], verification["payload"]["effective_ms"]),
                             ("verification", 8000, 3000))
            with journal(path) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM decisions").fetchone(), (2,))
                self.assertEqual(len(timeline(db, outputs[0]["call"]["call_id"])), 6)
            with patch("src.__main__.server") as server, redirect_stdout(StringIO()):
                server.return_value.__enter__.return_value.serve_forever.side_effect = KeyboardInterrupt
                self.assertEqual(main(["demo", "--scenario", "c", "--loan", "absent", "--verification", "delayed",
                                       "--no-browser", "--db", str(path)]), 0)
            fixture = scenario("c", "delayed", "absent", audit_version=RULE_VERSION)
            with journal(path) as db:
                self.assertEqual(timeline(db, fixture.call.call_id), fixture.events)
                self.assertIn("USD 946.60", report_for(db, fixture.call.call_id).turns[-1].text)
