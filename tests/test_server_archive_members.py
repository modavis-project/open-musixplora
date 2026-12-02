"""Public member qualification, exact-ID lookup and bilingual server/API behavior."""
from dataclasses import replace
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import archived_members
from build_record_files import member_path
from catalogue import Catalogue
from editions import Registry
from ops import bind_server_members as binding, zenodo_binding as zenodo
from ops.publication import bootstrap
from test_editions import bundle, running


def descriptor(data):
    return {"bytes": len(data), "sha256": sha256(data).hexdigest()}


def zip_bytes(members):
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        for name, value in members.items():
            archive.writestr(name, value)
    return buf.getvalue()


class ServerArchiveMemberTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        root = bundle(base, 1, new_id="4013925")
        self.cat = Catalogue(root)
        bootstrap(base, root.name)
        self.registry = Registry(self.cat, base)
        self.edition = self.registry.active
        self.db = self.edition.root / archived_members.DATABASE
        pin = sha256(b"index").hexdigest()
        self.deposit = {"record_id": "24567547", "version_doi": "10.5281/zenodo.24567547",
                        "record_url": "https://zenodo.org/records/24567547", "files": {"index": {"sha256": pin}}}
        archive = "records-0011.zip"
        ids = ("4013925", "A b", "B2817", "b2817", "c0132 ")
        native = {member_path(key): json.dumps({"id": key}).encode() for key in ids}
        graphs = {"data/cidoc-crm/4013925.ttl": b"Turtle sample", "data/modon/4013925.jsonld": b"JSON-LD sample"}
        self.graph_archive = "edition-components-" + "0" * 64 + ".zip"
        self.payloads = {}
        self.files = {"index.json": {"sha256": pin}}
        for name, members in ((archive, native), (self.graph_archive, graphs)):
            zipped = zip_bytes(members)
            self.payloads[zenodo.content_url("24567547", name)] = zipped
            self.files[name] = descriptor(zipped)
            for path, data in members.items():
                self.payloads[zenodo.member_url("24567547", name, path)] = data
        self.manifest = {"records": len(ids), "edition": {"id": self.edition.id}, "source_index_sha256": pin,
                         "shards": [{"name": archive, "first": ids[0], **self.files[archive]}]}
        self.locator = base / "locator.gz"
        rows = [{"id": key, "type": "Person", "archive": archive, "member": member_path(key),
                 **descriptor(native[member_path(key)])} for key in ids]
        self.locator.write_bytes(gzip.compress(b"".join(json.dumps(row).encode() + b"\n" for row in rows)))
        self.files["record-locations.jsonl.gz"] = descriptor(self.locator.read_bytes())
        self.snapshot = {"edition": self.manifest["edition"],
                         "recordLocations": {"rows": len(ids), **self.files["record-locations.jsonl.gz"]},
                         "componentBundle": {"path": self.graph_archive, **self.files[self.graph_archive]},
                         "components": {p: descriptor(data) for p, data in graphs.items()}}

    def build(self, **options):
        options.setdefault("rdf_from_bundle", False)
        with patch.object(zenodo, "get", side_effect=lambda url: BytesIO(self.payloads[url])):
            return binding.build_index(self.db, self.locator, self.manifest, self.snapshot, self.deposit, self.files, **options)

    def test_exact_lookup_and_bilingual_http(self):
        self.assertEqual(self.build(), 5)
        with running(self.cat, self.registry) as get:
            initial = json.loads(get("/version/1/api/v1/entities/4013925")[2])
            self.assertNotIn("archived_representations", initial)
            self.assertNotIn(b"/container/", get("/version/1/de/id/4013925", accept="text/html")[2])
            item = replace(self.edition, deposit=self.deposit)
            self.registry.active = self.registry.editions[item.id] = item
            with patch.object(zenodo, "get", side_effect=AssertionError("unexpected network read")):
                rec = json.loads(get("/version/1/api/v1/entities/4013925")[2])
                linked = rec["archived_representations"]
                self.assertEqual([x["format"] for x in linked], ["native-json", "cidoc-crm", "modon"])
                for fmt in linked:
                    self.assertEqual(descriptor(self.payloads[fmt["url"]]), {k:fmt[k] for k in ("bytes", "sha256")})
                for language in ("de", "en"):
                    html = get(f"/version/1/{language}/id/4013925", accept="text/html")[2]
                    for fmt in linked:
                        self.assertIn(fmt["url"].encode(), html)
                unusual = []
                for key in ("B2817", "b2817", "c0132 "):
                    doc = {"id": key}
                    archived_members.attach(doc, item)
                    exact, = doc["archived_representations"]
                    self.assertEqual(json.loads(self.payloads[exact["url"]])["id"], key)
                    unusual.append(exact["url"])
                self.assertEqual(len(set(unusual)), 3)
                for key in ("c0132", "unknown"):
                    doc = {"id": key}
                    archived_members.attach(doc, item)
                    self.assertNotIn("archived_representations", doc)
                stale = replace(item, deposit={**self.deposit, "record_id":"123"})
                doc = {"id": "4013925"}
                archived_members.attach(doc, stale)
                self.assertNotIn("archived_representations", doc)

    def test_archived_graph_copies_serve_exact_zip_bytes(self):
        for kind, ext in (("cidoc-crm", "ttl"), ("modon", "jsonld")):
            del self.payloads[zenodo.member_url("24567547", self.graph_archive, f"data/{kind}/4013925.{ext}")]
        self.assertEqual(self.build(rdf_from_bundle=True), 5)
        item = replace(self.edition, deposit=self.deposit)
        self.registry.active = self.registry.editions[item.id] = item
        with running(self.cat, self.registry) as get:
            doc = json.loads(get("/version/1/api/v1/entities/4013925")[2])
            native, *graphs = doc["archived_representations"]
            self.assertEqual(native["delivery"], "zenodo-member")
            for graph in graphs:
                self.assertEqual(graph["delivery"], "edition-copy")
                self.assertEqual(graph["archive_url"], zenodo.content_url("24567547", self.graph_archive))
                self.assertEqual(graph["url"], "https://musixplora.modavis.org/version/1/" + graph["member_path"])
                raw = get("/version/1/" + graph["member_path"])[2]
                self.assertEqual(descriptor(raw), {k:graph[k] for k in ("bytes", "sha256")})
                for language in ("de", "en"):
                    html = get(f"/version/1/{language}/id/4013925", accept="text/html")[2]
                    self.assertIn(graph["member_path"].encode(), html)
                    self.assertIn(graph["archive_url"].encode(), html)
                    self.assertNotIn((self.graph_archive + "/container/").encode(), html)

    def test_component_zip_hash_mismatch_blocks_archived_graph_copies(self):
        self.payloads[zenodo.content_url("24567547", self.graph_archive)] += b"!"
        with self.assertRaises((ValueError, OSError)):
            self.build(rdf_from_bundle=True)
        doc = {"id":"4013925"}
        archived_members.attach(doc, replace(self.edition, deposit=self.deposit))
        self.assertNotIn("archived_representations", doc)

    def test_corrupt_remote_graph_does_not_create_a_binding(self):
        self.payloads[zenodo.member_url("24567547", self.graph_archive, "data/cidoc-crm/4013925.ttl")] = b"wrong"
        with self.assertRaisesRegex(ValueError, "Published member differs"):
            self.build()
        doc = {"id": "4013925"}
        archived_members.attach(doc, replace(self.edition, deposit=self.deposit))
        self.assertNotIn("archived_representations", doc)
