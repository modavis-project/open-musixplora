import hashlib
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from ops import stage


class StageContextTests(unittest.TestCase):
    edition = "ed-" + "1" * 20
    catalogue = "mxp-" + "2" * 16

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.snapshot = self.root / "public-data"
        self.snapshot.mkdir()
        members = []
        for name in stage.SNAPSHOT_FILES[:-1]:
            payload = name.encode("ascii")
            (self.snapshot / name).write_bytes(payload)
            members.append({"name": name, "bytes": len(payload),
                            "sha256": hashlib.sha256(payload).hexdigest()})
        (self.snapshot / stage.SNAPSHOT_FILES[-1]).write_text(json.dumps({"files": members}))

        self.visualizations = self.root / "sidecars"
        self.sidecars = self.visualizations / self.edition
        self.sidecars.mkdir(parents=True)
        self.coverage = self.sidecars / "sound-coverage.json"
        self.coverage.write_text(json.dumps({
            "format": "openMusiXplora/sound-coverage/1", "edition": self.edition,
            "catalogue": self.catalogue, "instruments": [],
        }))

    def test_reviewed_assets_enter_only_the_isolated_build_context(self):
        filename = "public-data/" + stage.SNAPSHOT_FILES[-1]
        previous = stage.ROOT / filename
        original = previous.read_bytes() if previous.is_file() else None
        (self.snapshot / "unreviewed.txt").write_text("exclude")
        with stage.application_context(self.snapshot, self.visualizations, self.edition, self.catalogue) as (base, files):
            rows, _, _ = stage.inventory(base, files)
            names = {name for name, _, _ in rows}
            for module in ("edition_dates.py", "edition_credits.py"):
                self.assertIn(module, names)
                self.assertIn("!/" + module, (base / ".dockerignore").read_text().splitlines())
                self.assertIn(module, (base / "Dockerfile").read_text())
            self.assertEqual((base / filename).read_bytes(), (self.snapshot / stage.SNAPSHOT_FILES[-1]).read_bytes())
            self.assertIn(f"web/visualization-data/{self.edition}/sound-coverage.json", names)
            self.assertNotIn("public-data/unreviewed.txt", names)
            self.assertEqual(previous.read_bytes() if previous.is_file() else None, original)
        self.assertFalse(base.exists())

    def test_edition_one_staging_requires_the_final_links(self):
        import navigator_links
        with patch.object(navigator_links, "read", return_value=None):
            with self.assertRaisesRegex(ValueError, "prepared Edition 1 supplement"):
                with stage.application_context(self.snapshot, edition=navigator_links.EDITION):
                    self.fail("Incomplete Edition 1 context was accepted")

    def test_snapshot_payload_must_match_its_manifest(self):
        (self.snapshot / stage.SNAPSHOT_FILES[0]).write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "place-snapshot checksum mismatch"):
            stage.public_snapshot_files(self.snapshot)

    def test_sidecars_check_release_identity_and_pair_completeness(self):
        with self.assertRaisesRegex(ValueError, "do not match the catalogue release"):
            stage.visualization_files(self.visualizations, self.edition, "mxp-" + "3" * 16)
        (self.sidecars / "structured-search.sqlite").write_bytes(b"missing descriptor")
        with self.assertRaisesRegex(ValueError, "must be supplied together"):
            stage.visualization_files(self.visualizations, self.edition, self.catalogue)


    def test_no_start_checks_runtime_without_starting_replicas(self):
        release = "/verified/release"
        retained = f"{stage.REMOTE}/editions/{self.edition}"

        def remote(command, **kwargs):
            if "python3 editions.py" in command:
                return self.edition + "\n"
            if command.startswith("python3 - "):
                return retained + "\n"
            if command.startswith("if test -s"):
                return "registered\n"
            return ""

        for start in (False, True):
            with self.subTest(start=start):
                arguments = ["stage.py", "--reuse-bundle", "a" * 20]
                if not start:
                    arguments.append("--no-start")
                lock = MagicMock()
                lock.stdout = StringIO("locked\n")
                lock.stdin = StringIO()
                receipt = StringIO()
                with (
                    patch.object(sys, "argv", arguments),
                    patch.object(stage, "ssh", side_effect=remote) as ssh,
                    patch.object(stage, "reuse_bundle", return_value=(release, "a" * 20)),
                    patch.object(stage, "stage_image", return_value=("/verified/build", "b" * 20, None)),
                    patch.object(stage.subprocess, "Popen", return_value=lock),
                    redirect_stdout(receipt),
                ):
                    stage.main()
                calls = [entry.args[0] for entry in ssh.call_args_list]
                self.assertTrue(any("docker run --rm -i --network none" in cmd for cmd in calls))
                self.assertEqual(any(" up --wait" in cmd for cmd in calls), start)
                self.assertEqual(json.loads(receipt.getvalue())["replicas"], "healthy" if start else "not started")


if __name__ == "__main__":
    unittest.main()
