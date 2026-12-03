"""Rehearse public URL resolution offline against the full final Portable transport."""

import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from ops import edition_download, prepare_pages
import portable_graph_embeds


@unittest.skipUnless(os.environ.get("OPENMXP_TEST_PORTABLE_ZIP") and os.environ.get("OPENMXP_TEST_HDM_DIR"),
                     "set OPENMXP_TEST_PORTABLE_ZIP and OPENMXP_TEST_HDM_DIR for the full edition")
class FrozenPortableTests(unittest.TestCase):
    def test_native_zip_members_and_deposited_graph_bundle(self):
        release = json.loads(prepare_pages.INVENTORY.read_bytes())
        entries = edition_download.inventory()
        original = prepare_pages.DEPOSIT_SNAPSHOT.read_bytes()
        snapshot = json.loads(original)
        bundle = snapshot["componentBundle"]["path"]
        counts = {"json": 0, "component_zip": 0}
        with TemporaryDirectory() as work, ZipFile(os.environ["OPENMXP_TEST_PORTABLE_ZIP"]) as packaged:
            local = packaged.read("version/1/edition-snapshot.json")
            self.assertNotEqual(hashlib.sha256(local).hexdigest(), entries["edition-snapshot.json"]["sha256"])
            self.assertNotEqual(json.loads(local)["componentBundle"]["path"], bundle)
            catalogue = {"EDITION-1-FILES.json": prepare_pages.INVENTORY.read_bytes(),
                         "edition-snapshot.json": original, "index.json": packaged.read("version/1/index.json"),
                         "native-manifest.json": packaged.read("version/1/native/native-manifest.json")}
            hdm_dir = Path(os.environ["OPENMXP_TEST_HDM_DIR"])
            for name in ("hdm-collection-index.jsonl.gz", "START-HERE.md", "ro-crate-metadata.json"):
                catalogue[name] = (hdm_dir / name).read_bytes()
            metadata = {"metadata": {"publication_date": release["edition"]["issued"]}, "status": "published", "doi": release["version_doi"], "id": release["record_id"],
                        "files": [{"key": name, "size": row["bytes"]} for name, row in entries.items()]
                        + [{"key": name, "size": len(catalogue[name])} for name in ("EDITION-1-FILES.json", "ro-crate-metadata.json") if name not in entries]}

            def serve(url):
                """Resolve only the documented Zenodo API and archive routes; read exact distribution bytes."""
                address = urlsplit(url)
                self.assertEqual(address.netloc, "zenodo.org")
                path = unquote(address.path)
                if path == "/api/records/24567547":
                    return io.BytesIO(json.dumps(metadata).encode())
                if path.startswith("/api/records/24567547/files/") and path.endswith("/content"):
                    name = path.split("/")[5]
                    if name == bundle:
                        counts["component_zip"] += 1
                        return packaged.open("version/1/" + bundle)
                    if name in catalogue:
                        return io.BytesIO(catalogue[name])
                    return packaged.open("version/1/native/" + name)
                prefix = "/records/24567547/files/"
                self.assertTrue(path.startswith(prefix))
                name, member = path[len(prefix):].split("/container/", 1)
                self.assertNotEqual(name, bundle, "Zenodo cannot serve this ZIP's individual RDF members")
                archive = packaged.read("version/1/native/" + name)
                counts["json"] += 1
                with ZipFile(io.BytesIO(archive)) as nested:
                    return io.BytesIO(nested.read(member))

            site = Path(work) / "site"
            with patch.object(prepare_pages.zenodo_binding, "get", side_effect=serve):
                result = prepare_pages.stage(site, Path(packaged.filename), public_links=True)
            self.assertEqual(counts, {"json": 31, "component_zip": 1})
            self.assertEqual((site / "version/1/edition-snapshot.json").read_bytes(), local)
            current = json.loads((site / "version/1/edition-description-current.json").read_bytes())
            self.assertEqual(current["version_doi"], release["version_doi"])
            representations = site / "version/1/representations"
            manifest = json.loads((representations / "release.json").read_bytes())
            api = json.loads((representations / manifest["api"]).read_bytes())
            schemas = Path(prepare_pages.__file__).resolve().parents[1] / "web/api-schemas.json"
            live_schema = json.loads(schemas.read_bytes())["EditionResponsibilities"]
            self.assertEqual(api["components"]["schemas"]["EditionResponsibilities"], live_schema)
            self.assertEqual(len(current["responsibilities"]["source_catalogue"]["people"]), 52)
            self.assertEqual(current["edition"]["issued"], "2026-12-01")
            self.assertEqual(current["edition"]["source_data_cutoff"], "2026-07-13")
            self.assertEqual(current["edition"]["expected_frequency"], "annual")
            self.assertEqual(json.loads((site / "editions.json").read_bytes())["editions"][0]["issued"], "2026-12-01")
            self.assertIn("Further data editions are planned annually.", (site / "version/1/edition-description-en.html").read_text())
            self.assertNotIn("20 November 2026", (site / "version/1/documentation/en/identifiers.html").read_text())
            self.assertEqual((site / "version/1/edition-description.json").read_bytes(), packaged.read("version/1/edition-description.json"))
            viewer = (site / "version/1/record.html").read_text()
            footer = viewer.split('<details id="offline">')[1].split('</details>')[0]
            self.assertEqual(footer.count('href="static_editions_reader.py"'), 1)
            self.assertNotIn('href="records.zip"', footer)
            self.assertNotIn('href="portable-SHA256SUMS"', footer)
            self.assertIn('href="guides/en/offline-data.html"', footer)
            for relative in ("de/handbuch.html", "de/archive.html", "en/handbook.html", "en/archives.html"):
                handbook = (site / "version/1/documentation" / relative).read_text()
                self.assertIn('href="https://doi.org/10.5281/zenodo.24567547"', handbook)
                self.assertNotIn("Until publication", handbook)
                self.assertNotIn("Bis zur Veröffentlichung", handbook)
                self.assertIn("records-0011.zip/container/records/e1/4013925.json", handbook)
                self.assertIn(bundle + "/content", handbook)
                self.assertIn('href="../../data/modon/4013925.jsonld"', handbook)
            for relative in ("de/handbuch.html", "de/betrieb.html", "en/handbook.html", "en/operations.html"):
                article = (site / "version/1/documentation" / relative).read_text()
                self.assertNotIn("deployment to GitHub Pages is pending", article)
                self.assertNotIn("Bereitstellung auf GitHub Pages steht noch aus", article)
                self.assertIn('href="https://modavis-project.github.io/open-musixplora/version/1/record.html?lang='
                              + relative[:2] + '&amp;id=4013925"', article)
            status = json.loads((site / "version/1/publication.json").read_bytes())
            self.assertEqual(status["version_doi"], release["version_doi"])
            self.assertTrue(status["hdm_root"].endswith("/ro-crate-metadata.json/content"))
            settings = json.loads((site / "version/1/site.json").read_bytes())
            place_links = settings["placeLinks"]
            self.assertEqual(place_links["source_index_sha256"], entries["index.json"]["sha256"])
            def references(ident):
                shard = place_links["shards"][hashlib.sha256(ident.encode()).hexdigest()[:2]]
                data = (site / "version/1" / shard["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), shard["sha256"])
                self.assertEqual(len(data), shard["bytes"])
                return json.loads(data).get(ident, [])
            busoni = references("b2834")
            self.assertEqual(len(busoni), 9)
            self.assertEqual(sum(r[3]["binding"] == "source_attested" for r in busoni), 4)
            self.assertTrue(any(row[2] == "Empoli" and row[3]["binding"] == "exact_name" for row in busoni))
            self.assertTrue(any(row[2] == "Leipzig" and row[3]["id"] == "1002679" for row in busoni))
            self.assertFalse(any(row[2] == "Mons" for row in references("a0003")))
            self.assertFalse(any(row[2] == "Dresden, Leipzig" for row in references("6003059")))
            self.assertTrue(any(row[2] == "Erfurt" and row[3]["id"] == "1002683" for row in references("6003060")))
            self.assertIn('import("./place-links.mjs")', viewer)
            self.assertTrue((site / "version/1/place-links.mjs").is_file())
            for embed in portable_graph_embeds.FILES:
                self.assertEqual((site / "embeds" / embed).read_bytes(),
                                 (portable_graph_embeds.SOURCE / embed).read_bytes())
            self.assertIn("Build a graph embed", (site / "version/1/catalogue.mjs").read_text())
            self.assertIn("embeds/guide.html#de", (site / "version/1/visualizations-de.html").read_text())
            self.assertIn("embeds/guide.html", (site / "version/1/graph-en.html").read_text())
            self.assertIn("embeds/guide.html", (site / "version/1/guides/en/index.html").read_text())
            self.assertTrue(result["zenodo_member_links"])
            self.assertEqual(settings["zenodo"]["recordId"], "24567547")
            rdf = status["rdf_examples"]
            self.assertEqual(rdf["archive_url"], prepare_pages.zenodo_binding.content_url("24567547", bundle))
            self.assertEqual([item["href"] for item in settings["downloads"][-2:]],
                             ["data/cidoc-crm/4013925.ttl", "data/modon/4013925.jsonld"])
            for component in rdf["members"]:
                payload = (site / "version/1" / component["href"]).read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(), snapshot["components"][component["path"]]["sha256"])
