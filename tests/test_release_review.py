from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlencode
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

from src.__main__ import main
from src.final_worker import review_due
from src.fixtures import scenario
from src.ingestion import accept
from src.live import RULE_VERSION, live_feed
from src.release_review import comparison, facts_key, observed_trends, release_names
from src.reviewer import respond
from src.storage import journal
from src.workflow_samples import BASELINE, CANDIDATE, seed_workspace


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "workspace.db"

    def test_matched_release_changes_and_batch_entry_point(self):
        with patch("src.__main__.server") as server, redirect_stdout(StringIO()) as output:
            server.return_value.__enter__.return_value.server_port = 8001
            server.return_value.__enter__.return_value.serve_forever.side_effect = KeyboardInterrupt
            self.assertEqual(main(["workspace", "--no-browser", "--db", str(self.path)]), 0)
        self.assertIn("127.0.0.1:8001/queue", output.getvalue())
        with journal(self.path) as db:
            seed_workspace(db, 42)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM paired_runs").fetchone(), (11,))
            with patch("src.final_worker.transcribe_recording", side_effect=RuntimeError("audio test disabled")):
                review_due(db, self.path.parent, now=10**14)
            rows = {p["scenario"]: p for p in comparison(db, BASELINE, CANDIDATE, "accuracy")}
            self.assertEqual({k: p["classification"] for k, p in rows.items()}, {
                "December reminder": "new", "Overdue installment": "persistent",
                "Installment amount": "resolved", "Missing installment": "uncertain",
                "Balance reminder": "missing", "Scheduled payment": "clear",
            })
            self.assertEqual(rows["Balance reminder"]["candidate"], [])
            self.assertEqual(rows["December reminder"]["baseline"][0]["outcome"], "permitted")
            self.assertEqual(rows["December reminder"]["candidate"][0]["outcome"], "violation")
            self.assertEqual(release_names(db, paired=True), [BASELINE, CANDIDATE])
        status, _, page = self.request("/compare")
        self.assertEqual(status, "200 OK")
        for text in ("New violation", "Persistent violation", "Resolved violation", "Uncertain comparison",
                     "Missing pair", "No matching call", "Clear in both releases"):
            self.assertIn(text, page)
        self.assertIn("/final/" + rows["December reminder"]["baseline"][0]["call_id"], page)
        self.assertIn("/final/" + rows["December reminder"]["candidate"][0]["call_id"], page)
        self.assertEqual(self.request("/compare", policy="invalid")[0], "400 Bad Request")
        self.assertEqual(self.request("/")[1]["Location"], "/queue")

    def test_different_facts_and_rules_cannot_be_paired(self):
        with journal(self.path) as db:
            for release, audit, date, identity in (("old", RULE_VERSION, "2015-12-01", "old"),
                                                   ("new", RULE_VERSION, "2015-12-02", "different-fact"),
                                                   ("new", "different-rules", "2015-12-01", "different-rules")):
                fixture = scenario("a", "on-time", "on-time", audit_version=audit)
                call = replace(fixture.call, call_id=identity, scenario="Same scenario", agent_release=release)
                for event in fixture.events:
                    payload = replace(event.payload, due_date=date) if event.kind == "loan" else event.payload
                    accept(db, call, replace(event, call_id=identity, event_id=identity+"/"+str(event.sequence), payload=payload))
                db.execute("INSERT INTO paired_runs VALUES (?,?)", (identity, "fixture"))
                db.commit()
            rows = comparison(db, "old", "new", "accuracy")
            self.assertEqual(len(rows), 3)
            self.assertEqual({row["classification"] for row in rows}, {"missing"})
        fixture = scenario("a", "on-time", "on-time")
        event = next(e for e in fixture.events if e.kind == "loan")
        equivalent = replace(event, payload=replace(event.payload, scheduled="0945.6000", source="Other source"))
        self.assertEqual(facts_key((event,), event.payload.loan_id, "1"),
                         facts_key((equivalent, equivalent), event.payload.loan_id, "1"))
        changed_verification = next(e for e in fixture.events if e.kind == "verification")
        self.assertNotEqual(facts_key((event,), event.payload.loan_id, "1"),
                            facts_key((event, changed_verification), event.payload.loan_id, "1"))

    def test_trends_count_distinct_calls_and_show_mix_and_zero(self):
        with journal(self.path) as db:
            seed_workspace(db, 42)
            fixture = scenario("b", "on-time", "on-time", 299, audit_version=RULE_VERSION)
            call = replace(fixture.call, agent_release=CANDIDATE, started_utc="2015-11-30T20:30:00Z")
            for event in fixture.events[:-1]:
                accept(db, call, event)
            quote = fixture.events[-2]
            second = replace(quote, sequence=quote.sequence+1, event_id="second-quote", occurred_ms=6000, received_ms=6000,
                             payload=replace(quote.payload, turn_id="t4", sequence=4))
            accept(db, call, second)
            accept(db, call, replace(fixture.events[-1], sequence=second.sequence+1))
            pending = {s["policy"]: s for s in observed_trends(db, "2015-11-30", "2015-11-30", CANDIDATE)}
            self.assertEqual((pending["accuracy"]["flagged"], pending["accuracy"]["assessed"]), (1, 0))
            with patch("src.final_worker.transcribe_recording", side_effect=RuntimeError("audio test disabled")):
                review_due(db, self.path.parent, now=10**14)
            row = next(r for r in observed_trends(db, "2015-11-30", "2015-11-30", CANDIDATE)
                       if r["policy"] == "accuracy")
            self.assertEqual(row["eligible"], 2)
            self.assertEqual(row["assessed"], 2)
            self.assertEqual(row["flagged"], 1)
            self.assertEqual(row["affected_rate"], .5)
            self.assertEqual(row["coverage"], 1)
            self.assertEqual(row["languages"], {"en": 1, "mixed": 1})
            self.assertEqual(len([a for a in live_feed(db, call.call_id)["alerts"] if a["policy"] == "accuracy"]), 2)
        status, _, page = self.request("/trends", start="2015-12-01", end="2015-12-01", release=CANDIDATE)
        self.assertEqual(status, "200 OK")
        self.assertIn("Previous window 2015-11-30 through 2015-11-30", page)
        self.assertIn("+50.0 pp", page)
        self.assertEqual(self.request("/trends", start="wrong")[0], "400 Bad Request")
        _, _, page = self.request("/trends", start="2015-01-01", end="2015-01-01", release=CANDIDATE)
        self.assertIn("No eligible calls", page)
        self.assertIn("—", page)

    def request(self, path, **params):
        env = {"PATH_INFO": path, "QUERY_STRING": urlencode(params), "REQUEST_METHOD": "GET"}
        status = []
        body = b"".join(respond(self.path, "", env, lambda s, h: status.append((s, dict(h)))))
        return *status[0], body.decode()

    def test_named_release_fixture_replay_pairs_from_cli(self):
        for release, version in (("first", "a"), ("second", "b")):
            with patch("src.__main__.server") as server, redirect_stdout(StringIO()):
                server.return_value.__enter__.return_value.serve_forever.side_effect = KeyboardInterrupt
                self.assertEqual(main(["demo", "--scenario", version, "--release", release, "--pair",
                                       "Same installment", "--db", str(self.path), "--no-browser"]), 0)
        with journal(self.path) as db:
            review_due(db, self.path.parent, now=10**14)
            row, = comparison(db, "first", "second", "accuracy")
            self.assertEqual((row["scenario"], row["classification"]), ("Same installment", "new"))
            self.assertEqual(release_names(db, paired=False), [])
