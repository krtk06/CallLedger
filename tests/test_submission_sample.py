"""Exercise offline provisioning and the packaged sample's real entry point."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from release import build
from src.__main__ import main
from src.final_queue import final_document
from src.reviewer import respond
from src.sample_setup import prepare_model, prepare_runtime, provision_sample, runtime_path, use_installed_runtime, verify_wheelhouse
from src.storage import journal
from src.submission_sample import completed_sample


class SubmissionSampleTests(unittest.TestCase):
    def test_release_builder_packages_verified_assets_and_checksum(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            source = root / "README.md"
            source.write_text("Sample instructions", encoding="utf-8")
            (root / "private.db").write_bytes(b"local journal")
            wheels = root / "wheelhouse"
            wheels.mkdir()
            (wheels / "example.whl").write_bytes(b"wheel")
            model = root / "model"
            model.mkdir()
            (model / "weights").write_bytes(b"model")
            archive = root / "dist" / "sample.zip"
            tracked = CompletedProcess([], 0, stdout=b"README.md\0")
            args = ["build", "--output", str(archive), "--wheelhouse", str(wheels)]
            sources = ((model, "example/model", "revision", {"weights": sha256(b"model").hexdigest()}),)
            with (patch.object(build.Path, "cwd", return_value=root),
                  patch.object(build, "ROOT", root), patch.object(build, "MODEL_SOURCES", sources),
                  patch.object(build, "run", return_value=tracked) as git,
                  patch.object(build, "verify_wheelhouse") as verify,
                  patch.object(sys, "argv", args), redirect_stdout(StringIO())):
                verify.side_effect = ValueError("invalid wheel")
                with self.assertRaisesRegex(ValueError, "invalid wheel"):
                    build.main()
                self.assertFalse(archive.exists())
                verify.side_effect = None
                build.main()
                git.assert_called_with(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)
                verify.assert_called_with(wheels)
            with ZipFile(archive) as output:
                self.assertEqual(output.namelist(), [
                    "README.md", "assets/wheelhouse/example.whl", "assets/models/model/weights",
                ])
                self.assertEqual(output.read("assets/models/model/weights"), b"model")
            expected = sha256(archive.read_bytes()).hexdigest()
            self.assertEqual(archive.with_suffix(".zip.sha256").read_text(), f"{expected}  sample.zip\n")

    def test_offline_setup_verifies_assets_and_publishes_runtime_once(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            model = root / "assets/models/model"
            model.mkdir(parents=True)
            (model / "model.bin").write_bytes(b"model")
            installed = root / "runtime/audio"
            files = {"model.bin": sha256(b"model").hexdigest()}
            target = root / "model"
            prepare_model(target, "publisher/model", "version", files, root / "assets")
            (model / "model.bin").write_bytes(b"bad")
            prepare_model(target, "publisher/model", "version", files, root / "assets")
            self.assertEqual((target / "model.bin").read_bytes(), b"model")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                prepare_model(root / "bad/model", "publisher/model", "version", files, root / "assets")
            self.assertFalse((root / "bad/model/model.bin").exists())

            wheels = root / "assets/wheelhouse"
            wheels.mkdir()
            (wheels / "audio.whl").write_bytes(b"wheel")
            lock = root / "wheel.sha256"
            lock.write_text(sha256(b"wheel").hexdigest() + "  audio.whl\n", encoding="ascii")
            with patch("src.sample_setup.WHEEL_LOCK", lock):
                self.assertNotEqual(runtime_path().name, installed.name)
                verify_wheelhouse(wheels)
                (wheels / "audio.whl").write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    verify_wheelhouse(wheels)
                (wheels / "audio.whl").write_bytes(b"wheel")
                (wheels / "extra.whl").touch()
                with self.assertRaisesRegex(ValueError, "pinned"):
                    verify_wheelhouse(wheels)
                (wheels / "extra.whl").unlink()
                with patch("src.sample_setup.runtime_path", return_value=installed), patch("src.sample_setup.run") as pip:
                    pip.side_effect = lambda args, **_: Path(args[args.index("--target")+1]).mkdir()
                    with patch.object(sys, "path", sys.path.copy()):
                        use_installed_runtime()
                        self.assertNotIn(str(installed), sys.path)
                    prepare_runtime(root / "assets")
                    prepare_runtime(root / "assets")
                    pip.assert_called_once()
                    self.assertIn("--no-index", pip.call_args.args[0])
                    with patch.object(sys, "path", sys.path.copy()):
                        use_installed_runtime()
                        use_installed_runtime()
                        self.assertEqual(sys.path.count(str(installed.resolve())), 1)
                self.assertTrue((installed / ".ready").exists())
            with patch("src.sample_setup.sys.platform", "win32"), patch("src.sample_setup.platform.machine", return_value="AMD64"):
                with self.assertRaisesRegex(ValueError, "wheelhouse and models"):
                    provision_sample(root / "invalid")

    def test_packaged_cli_publishes_all_reports_and_links(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "sample.sqlite3"
            audio = {"status": "transcribed", "settings": {}, "segments": [], "digital_gaps": []}
            with patch("src.__main__.provision_sample") as provision, patch("src.__main__.server") as server, \
                    patch("src.final_worker.transcribe_recording", return_value=audio) as transcribe, \
                    redirect_stdout(StringIO()) as terminal:
                server.return_value.__enter__.return_value.server_port = 35000
                self.assertEqual(main(["sample", "--port", "0", "--no-browser", "--db", str(path)]), 0)
                provision.assert_called_once_with(None)
                self.assertEqual(transcribe.call_count, 2)
                links = server.call_args.kwargs["sample_links"]
                self.assertIn("27 calls, 24 final reports and 2 transcribed recordings", terminal.getvalue())
                self.assertIn("http://127.0.0.1:35000/queue", terminal.getvalue())
                listed = []
                body = b"".join(respond(path, "", {"PATH_INFO": "/queue", "REQUEST_METHOD": "GET"},
                                       lambda status, headers: listed.append(status), sample_links=links))
                self.assertEqual(listed, ["200 OK"])
                self.assertIn(b"Unseen conversation", body)
                self.assertIn(b"Hindi recording", body)
                self.assertIn(b"Rejected handoff", body)
                with journal(path) as db:
                    replayed, _ = completed_sample(db, None)
                    self.assertEqual(replayed, {"calls": 27, "reports": 24, "recordings": 2})
                    self.assertEqual(db.execute("SELECT count(*) FROM final_reports").fetchone(), (24,))
                    defense = final_document(db, links[0][1].split("/")[-1])
                    self.assertEqual(defense["policies"]["credentials"]["outcome"], "violation")
                    alert, = defense["live_alerts"]
                    self.assertEqual((alert["policy"], alert["decision_ms"], alert["turn_ids"]),
                                     ("credentials", 9200, ["t1", "t4"]))
                    self.assertEqual({r["kind"] for r in defense["handoff"]["requests"]}, {"pause", "transfer"})
                    unseen = final_document(db, links[1][1].split("/")[-1])
                    self.assertEqual(unseen["audio"]["status"], "transcribed")
                    self.assertTrue(any(row["kind"] == "loan" for row in unseen["receipts"]))
                self.assertEqual(transcribe.call_count, 2)
