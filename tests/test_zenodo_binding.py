"""Future deposit bindings use simulated published records and make no network requests."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from catalogue import Catalogue
from editions import Edition, LiveRegistry
from ops.publication import bind_zenodo, bootstrap, publish, select
from test_editions import NOTE, bundle, running, staged


def published(root, entry, rid):
    edition = Edition.read(root)
    url = "https://zenodo.org/api/records/" + rid
    doi = "10.5281/zenodo." + rid
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("record.json", json.dumps({"id": "A b", "version": entry["number"]}))
    carrier = stream.getvalue()
    index = {"format":"openMusiXplora-portable-records/1",
             "edition":{"id":root.name, "number":entry["number"], "issued":entry["issued"],
                        "catalogue":edition.base, "place_snapshot":edition.supplement, "source_fingerprints":edition.fingerprints},
             "counts":{"records":entry["original_ids"]},
             "archive":{"name":"records.zip", "bytes":len(carrier), "sha256":hashlib.sha256(carrier).hexdigest()}}
    index_bytes = json.dumps(index).encode()
    remote = {}
    files = []
    for name, data in (("index.json", index_bytes), ("records.zip", carrier)):
        address = url + "/files/" + name + "/content"
        files.append({"key":name, "size":len(data), "links":{"self":address}})
        remote[address] = data
    remote[url] = json.dumps({"id":int(rid), "status":"published", "doi":doi, "conceptdoi":"10.5281/zenodo.9", "files":files}).encode()
    return remote, doi, hashlib.sha256(index_bytes).hexdigest()


class DepositBindings(unittest.TestCase):
    def test_two_editions_keep_both_deposits_across_default_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = bundle(root, 1)
            state = bootstrap(root, first.name)
            one, doi, pin = published(first, state["editions"][first.name], "101")
            cat = Catalogue(first)
            with running(cat, LiveRegistry(cat, root)) as get:
                self.assertNotIn("deposit", json.loads(get("/api/v1/release")[2])["edition"])
                with patch("ops.zenodo_binding.get", side_effect=lambda url: BytesIO(one[url])):
                    state = bind_zenodo(root, first.name, "101", doi, pin)
                self.assertEqual(state, bind_zenodo(root, first.name, "101", doi, pin))
                with self.assertRaisesRegex(ValueError, "Cannot replace"):
                    bind_zenodo(root, first.name, "102", "10.5281/zenodo.102", pin)
                second = staged(bundle(root, 2))
                state = publish(root, second.name, NOTE)
                two, next_doi, other = published(root / second.name, state["editions"][second.name], "102")
                with patch("ops.zenodo_binding.get", side_effect=lambda url: BytesIO(two[url])):
                    bind_zenodo(root, second.name, "102", next_doi, other)
                select(root, first.name)
                editions = json.loads(get("/api/v1/editions")[2])["editions"]
                self.assertEqual([e["deposit"]["version_doi"] for e in editions], [next_doi, doi])
                for number, expected_doi in [(1, doi), (2, next_doi)]:
                    prefix = "/version/" + str(number)
                    ed = json.loads(get(prefix + "/api/v1/release")[2])["edition"]
                    self.assertEqual(ed["deposit"]["version_doi"], expected_doi)
                    data = get(prefix + "/de/downloads")[2].decode()
                    self.assertIn(ed["deposit"]["files"]["index"]["url"], data)
                    self.assertIn(ed["deposit"]["files"]["archive"]["sha256"], data)
                    entity = get(prefix + "/de/id/A%20b")[2].decode()
                    self.assertIn("DOI der Datenausgabe", entity)
                    self.assertIn("https://doi.org/" + expected_doi, entity)
                self.assertEqual(json.loads(get("/api/v1/release")[2])["edition"]["deposit"]["version_doi"], doi)

    def test_requires_released_number_matching_package_and_actual_public_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = bundle(root, 1)
            state = bootstrap(root, first.name)
            remote, doi, pin = published(first, state["editions"][first.name], "110")
            url = "https://zenodo.org/api/records/110"
            zip_url = url + "/files/records.zip/content"
            altered = remote[zip_url][:-1] + bytes([remote[zip_url][-1] ^ 1])
            for changes, expected, supplied in [
                ({url: remote[url].replace(b'"published"', b'"draft"')}, "published version", pin),
                ({}, "reviewed SHA", "0"*64),
                ({zip_url: altered}, "Published ZIP", pin),
            ]:
                with patch("ops.zenodo_binding.get", side_effect=lambda u: BytesIO(({**remote, **changes})[u])):
                    with self.assertRaisesRegex(ValueError, expected):
                        bind_zenodo(root, first.name, "110", doi, supplied)
            second = staged(bundle(root, 2))
            with self.assertRaisesRegex(ValueError, "published scholarly edition"):
                bind_zenodo(root, second.name, "110", doi, pin)
            publish(root, second.name, NOTE)
            with patch("ops.zenodo_binding.get", side_effect=lambda u: BytesIO(remote[u])):
                with self.assertRaisesRegex(ValueError, "different catalogue edition"):
                    bind_zenodo(root, second.name, "110", doi, pin)
            self.assertNotIn("deposit", json.loads((root / "published.json").read_text())["editions"][first.name])
