from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from build_record_files import build, MANIFEST, member_path
from build_static_site import binding, deposit_status
from ops.verify_native_deposit import canonical_plan, verify
from portable_records import PortableRecords, digest
from test_portable_records import fixture


class NativeBindingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.index = fixture(self.folder)
        data = json.loads(self.index.read_bytes())
        self.edition = data["edition"]
        self.edition["id"] = "ed-fixture"
        self.index.write_text(json.dumps(data))
        self.pin = digest(self.index.read_bytes())
        dest = self.folder / "native"
        self.inventory = build(self.index, dest, index_sha256=self.pin)
        self.manifest = dest / MANIFEST
        self.native_hash = digest(self.manifest.read_bytes())
        self.plan = canonical_plan(self.edition, "123")
        self.shard = self.inventory["shards"][0]
        self.zip = dest / self.shard["name"]

    def mock_zenodo(self, *, index="index.json", manifest=MANIFEST, shard=None):
        shard = shard or self.shard["name"]
        endpoint = "https://zenodo.org/api/records/123"
        files = [(index, self.index.read_bytes()), (manifest, self.manifest.read_bytes()), (shard, self.zip.read_bytes())]
        from urllib.parse import quote
        with PortableRecords(self.index) as reader:
            initial = self.shard["first"]
            named = "https://zenodo.org/records/123/files/" + quote(shard, safe="") + "/container/" + member_path(initial)
            self.named_route = named
            self.responses = {
                endpoint: json.dumps({
                    "id": "123", "status": "published", "doi": "10.5281/zenodo.123",
                    "conceptdoi": "10.5281/zenodo.122",
                    "files": [{"key": name, "size": len(raw)} for name, raw in files],
                }).encode(),
                named: reader.get_bytes(initial),
                **{endpoint + "/files/" + quote(name, safe="") + "/content": raw for name, raw in files},
            }
        self.archive_route = endpoint + "/files/" + quote(shard, safe="") + "/content"
        self.requests = []

        def small(url, limit):
            self.requests.append(url)
            self.assertLessEqual(len(self.responses[url]), limit)
            return self.responses[url]

        def get(url):
            self.requests.append(url)
            return BytesIO(self.responses[url])

        for patcher in (
            patch("ops.verify_native_deposit.zenodo.small", side_effect=small),
            patch("ops.verify_native_deposit.zenodo.get", side_effect=get),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_proof(self, proof):
        path = self.folder / "zenodo.json"
        path.write_text(json.dumps(proof))
        return path

    def test_requires_exact_remote_zip_and_named_member(self):
        self.mock_zenodo()
        proof = verify(self.manifest, self.index, self.pin, "123")
        self.assertEqual(proof["native_manifest_sha256"], self.native_hash)
        self.assertIn(self.named_route, self.requests)
        real = self.responses[self.archive_route]
        self.responses[self.archive_route] = real[:-1] + bytes([real[-1] ^ 1])
        with self.assertRaisesRegex(ValueError, "Published ZIP"):
            verify(self.manifest, self.index, self.pin, "123")
        self.responses[self.archive_route] = real
        self.responses[self.named_route] = b"{}"
        with self.assertRaisesRegex(ValueError, "individual JSON"):
            verify(self.manifest, self.index, self.pin, "123")

    def test_explicit_renamed_archives_keep_doi_and_escaped_member_links(self):
        index, manifest, shard = "Published index.json", "Published manifest.json", "Köln 01 + research.zip"
        self.mock_zenodo(index=index, manifest=manifest, shard=shard)
        self.plan["archive_layout"].update(
            portable_index=index, native_manifest=manifest, archives={self.shard["name"]: shard}
        )
        proof = verify(self.manifest, self.index, self.pin, plan=self.plan)
        cfg = binding(self.write_proof(proof), self.native_hash, self.edition,
                      index_pin=self.pin, shards=self.inventory["shards"])
        self.assertEqual(cfg["mode"], "zenodo")
        self.assertEqual(cfg["archiveNames"][self.shard["name"]], shard)
        self.assertIn("K%C3%B6ln%2001%20%2B%20research.zip/container/", self.named_route)
        self.assertIn(self.named_route, self.requests)
        self.assertEqual(deposit_status(cfg)["archiveLayout"], "native-zip-members")

    def test_record_layout_links_edition_without_assuming_zip_or_members(self):
        self.mock_zenodo(index="published-index.json", shard="future-structure.tar.gz")
        self.plan["archive_layout"] = {"mode": "record", "portable_index": "published-index.json"}
        proof = verify(self.manifest, self.index, self.pin, plan=self.plan)
        cfg = binding(self.write_proof(proof), self.native_hash, self.edition, index_pin=self.pin)
        self.assertEqual(cfg["mode"], "blocks")
        self.assertEqual(deposit_status(cfg), {
            "status": "verified", "archiveLayout": "record", "recordId": "123",
            "versionDoi": "10.5281/zenodo.123", "recordUrl": "https://zenodo.org/records/123",
        })
        self.assertEqual(len(self.requests), 2)
        self.assertTrue(self.requests[-1].endswith("/files/published-index.json/content"))
        with self.assertRaisesRegex(ValueError, "different edition or index"):
            binding(self.write_proof(proof), self.native_hash, self.edition, index_pin="1" * 64)

    def test_pending_placeholders_and_unsafe_layout_fail_before_network(self):
        with patch("ops.verify_native_deposit.zenodo.small") as network:
            pending = {**self.plan, "archive_layout": None, "record_id": None, "version_doi": None}
            with self.assertRaisesRegex(ValueError, "plan is pending"):
                verify(self.manifest, self.index, self.pin, plan=pending)
            self.plan["archive_layout"]["archives"] = {self.shard["name"]: "../secret.zip"}
            with self.assertRaisesRegex(ValueError, "single Zenodo filename"):
                verify(self.manifest, self.index, self.pin, plan=self.plan)
            network.assert_not_called()
        self.assertEqual(deposit_status({"mode": "blocks"}), {
            "status": "pending", "archiveLayout": None, "recordId": None, "versionDoi": None,
        })
