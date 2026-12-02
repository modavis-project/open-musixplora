import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from build_portable_records import json_bytes, write_blocks
from build_static_site import detach
from materialize_graph_files import build_files, verify_files, MANIFEST, INVENTORY
from portable_records import FORMAT, PortableRecords, digest


class DirectStaticGraphFilesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def edition(self, ids, *, number=3, fingerprint="fixture-graphs"):
        edition = {"id": fingerprint, "number": number}
        records = [(i, json_bytes({"edition": {"number": number, "fingerprint": fingerprint},
                    "profile": {"id": i, "label": i, "type": "Person", "relationships_count": 0},
                    "relationships": [], "identifiers": [], "statements": []})) for i in sorted(ids)]
        archive = self.root / "records.zip"
        with zipfile.ZipFile(archive, "x") as zipped:
            blocks = write_blocks(zipped, "records", records, target_size=350)
        index = self.root / "index.json"
        index.write_bytes(json_bytes({"format": FORMAT, "edition": edition, "metadata": {},
                          "archive": {"bytes": archive.stat().st_size, "name": archive.name,
                                      "sha256": digest(archive.read_bytes())},
                          "counts": {"records": len(records), "evidence": 0},
                          "blocks": {"records": blocks, "evidence": []}}))
        with PortableRecords(index) as reader:
            detach(reader, self.root / "blocks")
        notes = json_bytes({"edition": edition["id"], "notes": []})
        (self.root / "editorial-annotations.json").write_bytes(notes)
        pin = digest(index.read_bytes())
        (self.root / "site.json").write_bytes(json_bytes({"edition": edition, "indexSha256": pin,
                                                          "editorialNotesSha256": digest(notes)}))
        return pin

    def test_complete_coverage_recomputes_against_source_and_detects_tampering(self):
        pin = self.edition([" ID", "ID", "Ä "])
        dest = self.root / "data"
        manifest = build_files(self.root, dest, pin)
        self.assertEqual(verify_files(self.root, dest, pin), manifest)
        self.assertEqual(manifest["profiles"]["modon"]["files"], 3)
        self.assertTrue((dest / "modon" / "Ä .jsonld").is_file())
        with self.assertRaises(FileExistsError):
            build_files(self.root, dest, pin)
        # Consistently rewriting file, inventory AND coverage manifest must still fail.
        payload = b"<https://example.invalid/s> a <https://example.invalid/t> .\n"
        (dest / "cidoc-crm" / "ID.ttl").write_bytes(payload)
        with gzip.open(dest / INVENTORY, "rt") as stream:
            entries = list(map(json.loads, stream))
        entry = next(e for e in entries if e["id"] == "ID")
        old_size = entry["files"]["cidoc-crm"]["bytes"]
        entry["files"]["cidoc-crm"] = {"sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)}
        with gzip.open(dest / INVENTORY, "wb") as stream:
            for row in entries:
                stream.write(json_bytes(row))
        manifest["inventory"]["sha256"] = digest((dest / INVENTORY).read_bytes())
        manifest["profiles"]["cidoc-crm"]["bytes"] += len(payload) - old_size
        (dest / MANIFEST).write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, "projection"):
            verify_files(self.root, dest, pin)

    def test_unrepresentable_id_and_insufficient_storage_leave_no_partial_tree(self):
        pin = self.edition(["a", "path/escape"])
        dest = self.root / "data"
        with self.assertRaisesRegex(ValueError, "one static filename"):
            build_files(self.root, dest, pin)
        self.assertFalse(dest.exists())
        with self.assertRaisesRegex(OSError, "reserve"):
            build_files(self.root, dest, pin, minimum_free_bytes=2**62)
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.root.glob(".graph-build-*")))

    def test_case_collisions_refused_or_preserved_exactly(self):
        pin = self.edition(["B2817", "b2817"])
        p = self.root / "case-test"
        p.touch()
        is_insensitive = (self.root / "CASE-TEST").exists()
        dest = self.root / "data"
        if is_insensitive:
            with self.assertRaisesRegex(ValueError, "distinct"):
                build_files(self.root, dest, pin)
            self.assertFalse(dest.exists())
        else:
            build_files(self.root, dest, pin)
            self.assertNotEqual((dest / "modon/B2817.jsonld").read_bytes(), (dest / "modon/b2817.jsonld").read_bytes())
