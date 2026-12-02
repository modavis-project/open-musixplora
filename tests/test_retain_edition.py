import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ops.publication import publish, review, select
from ops.retain_edition import retain


def read(path):
    return json.loads(path.read_bytes())


NOTE = {"en": "Updated source data.", "de": "Aktualisierte Quelldaten."}


class RetainedFiles(unittest.TestCase):
    def test_stage_publish_repackage_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release = root / "release"
            downloads = release / "downloads"
            downloads.mkdir(parents=True)
            build = root / "build"
            public = build / "public-data"
            public.mkdir(parents=True)
            archive = root / "archive"
            base, snapshot = "mxp-" + "a" * 16, "ps-" + "b" * 20
            first, second, repacked = ["ed-" + n * 20 for n in ("1", "2", "3")]
            for name in ("catalogue.sqlite", "discovery.sqlite"):
                (release / name).write_bytes(b"base")
            (downloads / "manifest.json").write_text(json.dumps({"release": base, "files": []}))
            (downloads / "SHA256SUMS").write_text("verified separately")
            (build / "vocabulary-data.json").write_text("{}")
            files = []
            for name in ("place-snapshot.json", "place-snapshot.zip"):
                (public / name).write_bytes(b"place")
                files.append({"name": name, "bytes": 5, "sha256": hashlib.sha256(b"place").hexdigest()})
            (public / "place-snapshot-manifest.json").write_text(json.dumps({"version": snapshot, "files": files}))
            candidate = retain(release, build, archive, first, "2026-11-20")
            self.assertTrue((candidate / "catalogue.sqlite").samefile(release / "catalogue.sqlite"))
            self.assertEqual(retain(release, build, archive, first), candidate)
            self.assertEqual(candidate.parent.name, ".staged")
            self.assertFalse((archive / "numbers.json").exists())
            self.assertFalse((candidate / "edition.json").exists())
            with self.assertRaises(ValueError):
                retain(release, build, archive, first, "2026-12-05")

            def profile(folder, _previous):
                return {"semantic_id": (folder / "vocabulary-data.json").read_text(), "original_ids": 10}

            with patch("ops.publication.prepare", side_effect=profile):
                publish(archive, first, NOTE)
                original = archive / first
                self.assertEqual(read(original / "edition.json"), {"id": first, "number": 1, "issued": "2026-11-20"})
                # A presentation/package-only change retains the original edition and both byte sets.
                (downloads / "replacement").write_text("new verification method")
                (downloads / "replacement").replace(downloads / "SHA256SUMS")
                retain(release, build, archive, repacked)
                published = publish(archive, repacked, NOTE)
                self.assertEqual(published["current"], first)
                self.assertEqual(published["editions"][first]["package_revisions"][0]["id"], repacked)
                self.assertEqual((original / "downloads/SHA256SUMS").read_text(), "verified separately")
                self.assertEqual((archive / ".packages" / repacked / "downloads/SHA256SUMS").read_text(), "new verification method")
                self.assertEqual(read(archive / "numbers.json"), {"1": first})
                (build / "next").write_text('{"new": true}')
                (build / "next").replace(build / "vocabulary-data.json")
                with self.assertRaisesRegex(ValueError, "Retained file differs"):
                    retain(release, build, archive, first)
                second_stage = retain(release, build, archive, second, "2027-02-20")
                self.assertFalse((second_stage / "edition.json").exists())
                self.assertEqual(read(archive / "numbers.json"), {"1": first})
                with self.assertRaisesRegex(ValueError, "Publication notes"):
                    publish(archive, second, {"de": "Kurzer Hinweis"})
                self.assertFalse((archive / second).exists())
                self.assertEqual(publish(archive, second, NOTE)["current"], second)
                self.assertEqual(read(archive / "numbers.json"), {"1": first, "2": second})
                self.assertEqual(read(archive / "aliases.json"), {base: first, snapshot: first})
                select(archive, first)
                self.assertEqual(publish(archive, second, NOTE)["current"], first)
                # Retry repairs secondary indexes even if the commit was interrupted after publishing.
                (archive / "numbers.json").unlink()
                publish(archive, second, NOTE)
                self.assertEqual(read(archive / "numbers.json"), {"1": first, "2": second})
                row = review(archive, "2027-05-20", NOTE)["reviews"][0]
                self.assertEqual(row["edition"], first)
                self.assertEqual(len(review(archive, "2027-05-20", NOTE)["reviews"]), 1)
                self.assertEqual(len(read(archive / "published.json")["editions"]), 2)
