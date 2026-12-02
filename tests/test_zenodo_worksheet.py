import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from editions import Edition
from build_portable_records import json_bytes, write_blocks
from build_record_files import MANIFEST, build, stage_downloads, verify
from ops.prepare_zenodo import file_entry, prepare
from portable_records import FORMAT


def put(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def manifest_entry(path):
    item = file_entry(path)
    return {"name": item["filename"], "sha256": item["sha256"], "bytes": item["bytes"]}


def write_sums(path, files):
    path.write_text("".join(f"{file_entry(f)['sha256']}  {f.name}\n" for f in files), encoding="ascii")


class WorksheetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.downloads = self.root / "downloads"
        self.downloads.mkdir()
        put(self.downloads / "dataset.json", {"version": "mxp-test"})
        manifest = self.downloads / "manifest.json"
        put(manifest, {"release": "mxp-test", "files": [manifest_entry(self.downloads / "dataset.json")]})
        write_sums(self.downloads / "SHA256SUMS", [self.downloads / "dataset.json", manifest])
        overlay = self.root / "public-data"
        overlay.mkdir()
        place_files = [overlay / "place-snapshot.json", overlay / "place-snapshot.zip"]
        for path in place_files:
            path.write_bytes(b"place")
        self.supplement = overlay / "place-snapshot-manifest.json"
        put(self.supplement, {"version": "ps-test", "catalogue_release": "mxp-test", "files": [manifest_entry(p) for p in place_files]})
        put(self.root / "vocabulary-data.json", {})
        self.edition = Edition.read(self.root)
        put(self.root / "edition.json", {"number": 7, "issued": "2026-11-20", "id": self.edition.id})
        self.portable = self.root / "package"
        self.portable.mkdir()
        archive = self.portable / "records.zip"
        archive.write_bytes(b"archive")
        (self.portable / "portable_records.py").write_text("# bundled reader")
        (self.portable / "record.html").write_text('<meta name="openmusixplora-archive-url" content="">')
        self.index = self.portable / "index.json"
        self.data = {"format": FORMAT, "edition": {"number": 7, "issued": "2026-11-20", "id": self.edition.id,
                     "catalogue": "mxp-test", "place_snapshot": "ps-test", "source_fingerprints": self.edition.fingerprints},
                     "archive": {"name": archive.name, "bytes": archive.stat().st_size, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()},
                     "blocks": {"records": [], "evidence": []}, "counts": {"records": 0, "evidence": 0}}
        put(self.index, self.data)
        write_sums(self.portable / "portable-SHA256SUMS", [self.index, self.portable / "portable_records.py", self.portable / "record.html", archive])

    def test_numbered_edition_includes_overlay_provenance_vocabulary_and_portable_file_checksums(self):
        doc = prepare(self.root, ["Creator"], portable_index=self.index)
        self.assertEqual(doc["version"], "7")
        self.assertEqual(doc["release"], self.edition.id)
        self.assertEqual(doc["catalogue_release"], "mxp-test")
        self.assertTrue(doc["related_url"].endswith("/version/7/downloads"))
        self.assertEqual(doc["edition"]["source_fingerprints"], self.edition.fingerprints)
        self.assertEqual(doc["supplement_version"], "ps-test")
        files = {row["filename"] for row in doc["upload_files"]}
        self.assertTrue({"edition.json", "place-snapshot.json", "place-snapshot.zip", "place-snapshot-manifest.json",
                         "vocabulary-data.json", "records.zip", "index.json", "portable_records.py", "record.html", "portable-SHA256SUMS"} <= files)

    def test_individual_record_archives_and_public_download_directory(self):
        archive = self.portable / "records.zip"
        row = json_bytes({"profile": {"id": "s4066", "label": "Gottfried Silbermann"}})
        with zipfile.ZipFile(archive, "w") as zipped:
            blocks = write_blocks(zipped, "records", [("s4066", row)])
        self.data["archive"] = manifest_entry(archive)
        self.data["blocks"]["records"] = blocks
        self.data["counts"]["records"] = 1
        put(self.index, self.data)
        write_sums(self.portable / "portable-SHA256SUMS", [
            self.index, self.portable / "portable_records.py", self.portable / "record.html", archive
        ])
        native = self.root / "working-record-files"
        build(self.index, native, index_sha256=manifest_entry(self.index)["sha256"], loose=True)
        deposit = prepare(self.root, ["Creator"], portable_index=self.index, native_manifest=native / MANIFEST)
        self.assertEqual(deposit["individual_json_records"], {"count": 1, "manifest": MANIFEST, "zip_files": 1})
        files = {row["filename"]: row for row in deposit["upload_files"]}
        self.assertEqual(files["records-0001.zip"], file_entry(native / "records-0001.zip"))
        self.assertIn(MANIFEST, files)
        self.assertNotIn("s4066.json", files)
        with self.assertRaisesRegex(ValueError, "require their numbered edition"):
            prepare(self.root, ["Creator"], native_manifest=native / MANIFEST)
        with tempfile.TemporaryDirectory() as showcase:
            dest = Path(showcase) / "downloads"
            stage_downloads(self.root, self.portable, native, dest, move_native=True)
            self.assertEqual({p.name for p in dest.iterdir()}, {"edition", "portable", "native"})
            self.assertEqual(verify(dest / "native" / MANIFEST, dest / "portable/index.json", loose=True), 1)
            self.assertFalse(native.exists())

    def test_standalone_compatibility_and_mismatches(self):
        historical = prepare(self.downloads, ["Creator"])
        self.assertEqual(historical["version"], "mxp-test")
        self.assertNotIn("edition", historical)
        self.assertEqual(prepare(self.downloads, ["Creator"], self.supplement)["supplement_version"], "ps-test")
        with self.assertRaisesRegex(ValueError, "registered composite edition"):
            prepare(self.downloads, ["Creator"], portable_index=self.index)
        with self.assertRaisesRegex(ValueError, "differs from the archive file"):
            prepare(self.root, ["Creator"], portable_index=self.index, archive_url="https://example.org/other.zip")
        self.data["edition"]["number"] = 8
        put(self.index, self.data)
        with self.assertRaisesRegex(ValueError, "different data edition"):
            prepare(self.root, ["Creator"], portable_index=self.index)

    def test_three_navigator_projections_belong_to_same_numbered_edition(self):
        import contextlib
        import gzip
        import io
        from unittest.mock import patch

        import navigator_links as nl
        from ops.prepare_zenodo import sealed_navigator_inventory
        from ops.reconciliation.distributions import build as project

        put(self.root / "edition.json", {"number": 1, "issued": "2026-11-20", "id": self.edition.id})
        self.data["edition"]["number"] = 1
        put(self.index, self.data)
        write_sums(self.portable / "portable-SHA256SUMS", [self.index, self.portable / "portable_records.py",
                                                          self.portable / "record.html", self.portable / "records.zip"])
        with patch.object(nl, "EDITION", self.edition.id), patch.object(nl, "INDEX", file_entry(self.index)["sha256"]):
            record = {"source_id": "g1695", "source_type": "Person", "relation": "identity",
                      "target_id": "MDVS:ENTY:A0H5-9F27-7", "target_label": "Gräbner, Johann Heinrich",
                      "method": "documented-work-and-biography", "evidence": ["https://example.org/instrument"]}
            def project_revision(rows, folder):
                native = nl.document(rows)
                raw = self.root / "links.json"
                raw.write_bytes(nl.encoded(native))
                digest = nl.sha(raw.read_bytes())
                seal = self.root / "seal.json"
                version = 'nl-' + digest[:20]
                put(seal, {**{k: native[k] for k in ('edition', 'pod', 'counts', 'linked_records')},
                           **({'register_sources': native['register_sources']} if 'register_sources' in native else {}),
                           'sha256': digest, 'file': raw.name, 'version': version})
                with contextlib.redirect_stdout(io.StringIO()):
                    project(seal, folder)
                (folder / (version + '.json.gz')).write_bytes(gzip.compress(raw.read_bytes(), mtime=0))
                write_sums(folder / 'SHA256SUMS', sorted(folder.glob('*.gz')))
                manifest = folder / ('navigator-supplement-' + version + '.json')
                put(manifest, sealed_navigator_inventory(folder, seal))
                return manifest, version, digest

            folder = self.root / "navigator"
            manifest, version, digest = project_revision([record], folder)
            doc = prepare(self.root, [], portable_index=self.index, inventory_only=True, navigator_manifest=manifest)
            self.assertEqual(doc['navigator_supplement']['assertions'], 1)
            self.assertEqual(doc['navigator_supplement']['native_sha256'], digest)
            wanted = {p.name for p in folder.glob('*.gz')} | {manifest.name}
            self.assertEqual({r['filename'] for r in doc['upload_files']} & wanted, wanted)
            self.assertNotIn('navigator_supplement', prepare(self.root, [], inventory_only=True))
            with self.assertRaisesRegex(ValueError, 'matching registered'):
                prepare(self.downloads, [], navigator_manifest=manifest, inventory_only=True)
            qualified = {**record, 'source_id': 't0002', 'method': 'pod-original-identifier',
                         'target_id': 'MDVS:ENTY:ZX7S-R4GE-E', 'target_label': 'Test historical person',
                         'qualification': {'code': 'authority-date-discrepancy', 'event': 'death',
                             'catalogue_year': 1739, 'authority_year': 1730, 'authority': 'https://d-nb.info/gnd/13330406X',
                             'assessment': 'https://navigator.modavis.org/api/workbench/occurrences?actor=ZX7S-R4GE-E&status=authority_conflict',
                             'note': {'en': 'Test corpus difference', 'de': 'Abweichung im Testbestand'}}}
            city = {'source_id': '1002141', 'source_type': 'Place', 'relation': 'geographic-context',
                    'target_id': 'locadmin:36f575f9bb989a248f9640b8cb761d4699afa18280ece1fd',
                    'target_label': 'Boston', 'method': 'place-us-census-boundary',
                    'evidence': ['https://musixplora.modavis.org/version/1/api/v1/entities/1002141']}
            revision, new_version, new_digest = project_revision([record, qualified, city], self.root / 'revised')
            self.assertNotEqual(version, new_version)
            revised = prepare(self.root, [], inventory_only=True, navigator_manifest=revision)
            self.assertEqual(revised['navigator_supplement']['assertions'], 3)
            self.assertNotIn('register_sources', doc['navigator_supplement'])
            self.assertEqual(revised['navigator_supplement']['register_sources'],
                             {city['method']: nl.REGISTER_SOURCES[city['method']]})
            altered_seal = self.root / 'seal.json'
            receipt = json.loads(altered_seal.read_bytes())
            del receipt['register_sources']
            put(altered_seal, receipt)
            with self.assertRaisesRegex(ValueError, 'register sources'):
                sealed_navigator_inventory(self.root / 'revised', altered_seal)
            self.assertEqual(revised['navigator_supplement']['native_sha256'], new_digest)
            # Even a recompressed, syntactically valid but unrelated projection is refused.
            (folder / (version + '.csv.gz')).write_bytes(gzip.compress(b'other,columns\n'))
            with self.assertRaisesRegex(ValueError, 'Navigator CSV'):
                prepare(self.root, [], navigator_manifest=manifest, inventory_only=True)

    def test_inventory_preserves_pending_attribution(self):
        with self.assertRaisesRegex(ValueError, "confirmed creator"):
            prepare(self.root, [])
        doc = prepare(self.root, [], portable_index=self.index, inventory_only=True)
        self.assertEqual((doc["creators"], doc["pending_metadata"], doc["status"]), ([], ["creators"], "local_inventory"))

    def test_versioned_file_binding_from_the_hashed_viewer(self):
        url = "https://zenodo.org/api/records/123/files/records.zip/content"
        page = self.portable / "record.html"
        page.write_text(f'<meta name="openmusixplora-archive-url" content="{url}">')
        write_sums(self.portable / "portable-SHA256SUMS",
                   [self.index, self.portable / "portable_records.py", page, self.portable / "records.zip"])
        doc = prepare(self.root, ["Creator"], portable_index=self.index, archive_url=url)
        self.assertEqual(doc["portable_archive_url"], url)

    def test_changed_archive_or_source_bytes_fail(self):
        (self.portable / "records.zip").write_bytes(b"tamper!")
        with self.assertRaisesRegex(ValueError, "checksum"):
            prepare(self.root, ["Creator"], portable_index=self.index)
        (self.downloads / "dataset.json").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "changed"):
            prepare(self.root, ["Creator"])
