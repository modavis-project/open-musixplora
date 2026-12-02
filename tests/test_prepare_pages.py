import hashlib
import re
import io
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from ops.prepare_pages import attach_public_links, extract, preservation_links, presentation_description, local_deposit_metadata
from edition_credits import AFFILIATION, ORCID


class PreparePagesTests(unittest.TestCase):
    def test_extracts_only_the_pinned_regular_files(self):
        for name, mode in ((".nojekyll", stat.S_IFREG), ("version/1/index.html", stat.S_IFREG),
                           ("../oops", stat.S_IFREG), ("version/.env", stat.S_IFREG),
                           ("version/linked", stat.S_IFLNK)):
            with self.subTest(name=name), TemporaryDirectory() as temp:
                wrapped = io.BytesIO()
                with ZipFile(wrapped, "w") as archive:
                    info = ZipInfo(name)
                    info.external_attr = (mode | 0o644) << 16
                    archive.writestr(info, "example")
                data = wrapped.getvalue()
                right = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    extract(wrapped, Path(temp), {**right, "sha256": "f" * 64})
                if name in (".nojekyll", "version/1/index.html"):
                    extract(wrapped, Path(temp), right)
                    self.assertEqual((Path(temp) / name).read_text(), "example")
                else:
                    with self.assertRaisesRegex(ValueError, "Unexpected file"):
                        extract(wrapped, Path(temp), right)

    def test_public_links_require_anonymously_verified_release_and_member_bytes(self):
        with TemporaryDirectory() as temp:
            site = Path(temp)
            version = site / "version/1"
            (version / "native").mkdir(parents=True)
            path = version / "site.json"
            settings = {"native": {"mode": "blocks"}, "downloads": [],
                        "zenodo": {"status": "pending"}}
            before = json.dumps(settings).encode()
            path.write_bytes(before)
            edition = {"id": "ed-fixture", "number": 1}
            release = {"record_id": 24567547, "version_doi": "10.5281/zenodo.24567547", "edition": edition}
            with patch("ops.prepare_pages.zenodo_binding.version_metadata", side_effect=ValueError("draft")):
                with self.assertRaisesRegex(ValueError, "draft"):
                    attach_public_links(site, release, {})
            self.assertEqual(path.read_bytes(), before)
            dated = {**release, "edition": {**edition, "issued": "2026-12-01"}}
            for wrong in ("2026-11-20", None):
                with self.subTest(published_date=wrong), patch("ops.prepare_pages.zenodo_binding.version_metadata",
                                                            return_value={"metadata": {"publication_date": wrong}}):
                    with self.assertRaisesRegex(ValueError, "official edition date"):
                        attach_public_links(site, dated, {})
            files = {}
            def describe(data):
                return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            native = {"shards": [], "edition": edition, "source_index_sha256": describe(b"{}")["sha256"]}
            for name, data in {"index.json": b"{}", "native/native-manifest.json": json.dumps(native).encode()}.items():
                (version / name).write_bytes(data)
                files[Path(name).name] = describe(data)
            graphs = {"data/cidoc-crm/4013925.ttl": describe(b"rdf"), "data/modon/4013925.jsonld": describe(b"rdf")}
            bundle = io.BytesIO()
            with ZipFile(bundle, "w") as archive:
                for member in graphs:
                    archive.writestr(member, b"rdf")
                    target = version / member
                    target.parent.mkdir(parents=True)
                    target.write_bytes(b"rdf")
            files["bundle.zip"] = describe(bundle.getvalue())
            files["record-locations.jsonl.gz"] = describe(b"locators")
            locator = {"path": "record-locations.jsonl.gz", **files["record-locations.jsonl.gz"]}
            snapshot = {"edition": edition, "recordLocations": locator, "components": graphs,
                        "componentBundle": {"path": "bundle.zip", **files["bundle.zip"]}}
            data = json.dumps(snapshot).encode()
            deposited = site / "deposited-snapshot.json"
            deposited.write_bytes(data)
            local = json.dumps({**snapshot, "componentBundle": {"path": "different-package.zip"}}).encode()
            (version / "edition-snapshot.json").write_bytes(local)
            files["edition-snapshot.json"] = describe(data)
            with (patch("ops.prepare_pages.StaticEdition"), patch("ops.prepare_pages.exact_file"),
                  patch("ops.prepare_pages.DEPOSIT_SNAPSHOT", deposited), patch("ops.prepare_pages.publication_notes"),
                  patch("ops.prepare_pages.preservation_links", return_value=[{"href": n} for n in ("root", "index", "guide")]),
                  patch("ops.prepare_pages.zenodo_binding.version_metadata", return_value={"files": [{"key":"bundle.zip","size":len(bundle.getvalue())}]}),
                  patch("ops.prepare_pages.zenodo_binding.small", return_value=b"bad") as get_bundle):
                with self.assertRaisesRegex(ValueError, "Published component archive"):
                    attach_public_links(site, release, files)
                self.assertEqual(path.read_bytes(), before)
                get_bundle.return_value = bundle.getvalue()
                target.write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError, "Published graph member"):
                    attach_public_links(site, release, files)
                target.write_bytes(b"rdf")
                attach_public_links(site, release, files)
                get_bundle.assert_called_with("https://zenodo.org/api/records/24567547/files/bundle.zip/content",
                                              len(bundle.getvalue()))
            result = json.loads(path.read_bytes())
            self.assertEqual((version / "edition-snapshot.json").read_bytes(), local)
            self.assertEqual(result["zenodo"]["archiveLayout"], "native-zip-members")
            self.assertEqual(result["zenodo"]["recordUrl"], "https://zenodo.org/records/24567547")
            self.assertEqual([item["href"] for item in result["downloads"][-2:]], list(graphs))
            publication = json.loads((version / "publication.json").read_bytes())
            self.assertEqual(publication["rdf_examples"]["archive"], "bundle.zip")
            self.assertEqual({row["path"]: row["sha256"] for row in publication["rdf_examples"]["members"]},
                             {member: info["sha256"] for member, info in graphs.items()})

    def test_public_hdm_files_are_read_anonymously_and_compared_with_both_pins(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            payloads = {"hdm-collection-index.jsonl.gz": b"index", "START-HERE.md": b"read"}
            files = {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in payloads.items()}
            root = json.dumps({"@graph": [{"@id": name, "contentSize": str(row["bytes"]), "sha256": row["sha256"]}
                                          for name, row in files.items()]}).encode()
            (path / "ro-crate-metadata.json").write_bytes(root)
            payloads["ro-crate-metadata.json"] = root
            remote = {name: len(data) for name, data in payloads.items()}
            def serve(url):
                return io.BytesIO(payloads[url.split("/")[-2]])
            with (patch("ops.prepare_pages.INVENTORY", path / "files.json"),
                  patch("ops.prepare_pages.edition_download.entry", return_value={"sha256": hashlib.sha256(root).hexdigest()}),
                  patch("ops.prepare_pages.zenodo_binding.get", side_effect=serve)):
                links = preservation_links("24567547", remote, files)
                self.assertEqual([item["href"].split("/")[-2] for item in links],
                                 ["ro-crate-metadata.json", "hdm-collection-index.jsonl.gz", "START-HERE.md"])
                payloads["hdm-collection-index.jsonl.gz"] = b"wrong"
                with self.assertRaisesRegex(ValueError, "HDM component"):
                    preservation_links("24567547", remote, files)

    def test_portable_attribution_preserves_archived_description(self):
        for published in (True, False):
            with self.subTest(published=published), TemporaryDirectory() as temp:
                root = Path(temp)
                release = {"edition": {"id": "ed-1", "number": 1}, "version_doi": "10.5281/zenodo.24567547"}
                archived = root / "edition-description.json"
                archived.write_bytes(b'{"responsibilities": {}}')
                (root / "site.json").write_text('{"downloads": []}')
                graph = {"@type": "Dataset", "isBasedOn": [{"name": "musiXplora", "identifier": "historic"}, {"identifier": "places"}]}
                for lang in ("de", "en"):
                    (root / f"edition-description-{lang}.html").write_text(
                        '<script type="application/ld+json">' + json.dumps(graph) + '</script><a href="./edition-description.json">JSON</a>'
                        + '<section id="credits">Old credits</section>')
                presentation_description(root, release, published=published)
                self.assertEqual(archived.read_bytes(), b'{"responsibilities": {}}')
                site = json.loads((root / "site.json").read_bytes())
                current = json.loads((root / site["editionDescription"]).read_bytes())
                self.assertEqual(len(current["responsibilities"]["source_catalogue"]["people"]), 52)
                source = current["responsibilities"]["source_catalogue"]
                self.assertEqual((len(source["team_as_listed"]), source["team_list_date"]), (12, "2022-12-19"))
                self.assertNotIn("Fojan Gharibnejad", source["team_as_listed"])
                self.assertEqual("version_doi" in current, published)
                for lang in ("de", "en"):
                    page = (root / f"edition-description-{lang}.html").read_text()
                    self.assertIn(AFFILIATION, page)
                    self.assertIn("Shafagh Aghaei", page)
                    self.assertIn(f'./record.html?lang={lang}&amp;id=g1997', page)
                    self.assertIn(f'./record.html?lang={lang}&amp;id=f0394', page)
                    structured = json.loads(re.search(r'<script[^>]*>(.*?)</script>', page).group(1))
                    self.assertEqual(structured["creator"]["@id"], ORCID)
                    self.assertEqual(structured["isBasedOn"][0]["editor"]["name"], "Josef Focht")
                    self.assertEqual(len(structured["isBasedOn"][0]["contributor"]), 51)
                    self.assertEqual(structured["isBasedOn"][1]["identifier"], "places")

    def test_draft_preparation_links_to_verified_local_deposit_documentation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "site.json").write_text('{"downloads": []}')
            local_deposit_metadata(root)
            items = json.loads((root / "site.json").read_bytes())["downloads"]
            self.assertEqual([item["href"] for item in items], ["deposit-metadata/START-HERE.md",
                                                               "deposit-metadata/ro-crate-metadata.json"])
            for item in items:
                self.assertEqual(hashlib.sha256((root / item["href"]).read_bytes()).hexdigest(), item["sha256"])
