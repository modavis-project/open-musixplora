import gzip
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from editions import Edition, sha256
from ops.publication import bind_zenodo, bootstrap
from ops.recovery import capture, restore
from test_editions import bundle
from test_zenodo_binding import published


class RecoveryTest(unittest.TestCase):
    def test_restore_from_verified_files_and_abort_cleanly_on_changed_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "register"
            archive.mkdir()
            source = bundle(archive, 1)
            assets = root / "assets"
            assets.mkdir()
            downloads = source / "downloads"
            manifest_path = downloads / "manifest.json"
            manifest = json.loads(manifest_path.read_bytes())
            compressed = downloads / "catalogue.sqlite.gz"
            compressed.write_bytes(gzip.compress((source / "catalogue.sqlite").read_bytes(), mtime=0))
            manifest["files"].append({"name":compressed.name, "bytes":compressed.stat().st_size, "sha256":sha256(compressed)})
            manifest_path.write_text(json.dumps(manifest))
            sums = [f"{sha256(p)}  {p.name}\n" for p in sorted(downloads.iterdir())]
            (downloads / "SHA256SUMS").write_text("".join(sums))
            key = Edition.read(source).id
            descriptor = json.loads((source / "edition.json").read_bytes())
            descriptor["id"] = key
            (source / "edition.json").write_text(json.dumps(descriptor))
            source = source.rename(archive / key)
            state = bootstrap(archive, key)
            fixture, doi, digest = published(source, state["editions"][key], "201")
            with patch("ops.zenodo_binding.get", side_effect=lambda url: BytesIO(fixture[url])):
                bind_zenodo(archive, key, "201", doi, digest)
            inventory = capture(archive)
            for folder in ("downloads","public-data"):
                for file in (source / folder).iterdir():
                    shutil.copyfile(file, assets / file.name)
            shutil.copyfile(source / "vocabulary-data.json", assets / "vocabulary-data.json")
            destination = root / "result"
            restore(inventory, assets, destination)
            self.assertEqual((destination / "published.json").read_bytes(),(archive / "published.json").read_bytes())
            self.assertEqual(sha256(destination / key / "catalogue.sqlite"),sha256(source / "catalogue.sqlite"))
            with self.assertRaisesRegex(ValueError, "new destination"):
                restore(inventory, assets, destination)
            (assets / "example.txt").write_text("altered")
            with self.assertRaisesRegex(ValueError, "length differs"):
                restore(inventory, assets, root / "bad")
            self.assertFalse((root / "bad").exists())
            self.assertEqual(list(root.glob(".restoring-*")),[])
            (source / "downloads" / "example.txt").write_text("changed on primary storage")
            with self.assertRaisesRegex(ValueError, "changed distribution"):
                capture(archive)
