"""Check the publication guard and HTTP contract below a GitHub project path."""

from functools import partial
import errno
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from build_static_site import detach
from ops.check_codeberg_pages import check_delivery
from ops.github_pages import ProjectFiles, check
from ops.package_static_pages import package
from portable_records import PortableRecords, digest
from static_editions_reader import StaticEdition
from static_routes import generate
from test_portable_records import fixture


class QuietProject(ProjectFiles):
    def log_message(self, *args):
        pass


class GitHubPagesChecks(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.host = Path(temporary.name)
        self.site = self.host / "site"
        self.edition = {"number": 1, "id": "ed-" + "1" * 20, "issued": "2026-11-20"}
        generate(self.site, self.edition)
        (self.site / ".nojekyll").touch()
        self.version = self.site / "version/1"
        self.version.mkdir(parents=True)
        index = fixture(self.version)
        data = json.loads(index.read_bytes())
        index.write_text(json.dumps(dict(data, metadata={}, edition=self.edition)))
        self.pin = digest(index.read_bytes())
        with PortableRecords(index) as reader:
            detach(reader, self.version / "blocks")
        (self.version / "records.zip").unlink()
        self.config = {"edition": self.edition, "preview": False,
                       "indexSha256": self.pin, "native": {"mode": "blocks"}}
        self.write_config()
        (self.version / "discovery").mkdir()
        (self.version / "discovery/index.json").write_text("{}")
        for name in ("index.html", "record.html", "catalogue.mjs", "record-site.mjs", "native-record-links.js"):
            (self.version / name).write_text("\n")

    def write_config(self):
        (self.version / "site.json").write_text(json.dumps(self.config))

    def test_packages_on_a_filesystem_without_hard_links(self):
        destination = self.host / 'pages.zip'
        with patch('ops.package_static_pages.os.link', side_effect=PermissionError(errno.EPERM, 'unsupported')):
            result = package(self.site, destination)
            with ZipFile(destination) as archived:
                self.assertEqual(archived.read('editions.json'), (self.site/'editions.json').read_bytes())
            self.assertEqual(result['sha256'], digest(destination.read_bytes()))
            with self.assertRaisesRegex(ValueError, 'new ZIP'):
                package(self.site, destination)

    def test_refuses_preview_wrong_source_and_hidden_files(self):
        edition = self.edition["id"]
        report = check(self.site, edition, self.pin)
        self.assertEqual((report["records"], report["evidence"]), (4, 1))
        with self.assertRaisesRegex(ValueError, "expected Navigator supplement"):
            check(self.site, edition, self.pin, navigator_revision="nl-5d29b6614a613e13fed8")
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            check(self.site, "ed-" + "2" * 20, self.pin)
        with self.assertRaisesRegex(ValueError, "index pin"):
            check(self.site, edition, "0" * 64)
        (self.site / ".env").touch()
        with self.assertRaisesRegex(ValueError, "Unexpected publication path"):
            check(self.site, edition, self.pin)
        (self.site / ".env").unlink()
        self.config["preview"] = True
        self.write_config()
        with self.assertRaisesRegex(ValueError, "--published"):
            check(self.site, edition, self.pin)

    def test_delivery_at_nested_path_and_custom_404(self):
        prefix = "/open-musixplora-portable/"
        (self.host / "private.txt").write_text("outside the site")
        (self.site / "outside.txt").symlink_to(self.host / "private.txt")
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietProject, site=self.site, prefix=prefix)) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                origin = f"http://127.0.0.1:{server.server_port}"
                base = origin + prefix
                report = check_delivery(self.site, base, 1, self.pin, "b ", check_404=True)
                self.assertTrue(report["record_url"].endswith("?lang=en&id=b+"))
                with StaticEdition(base + "version/1/", self.pin) as hosted:
                    self.assertEqual(hosted.get("B")["profile"]["id"], "B")
                    self.assertEqual(hosted.get("ev-0", "evidence")["source_row"], 0)
                for path in (base + "outside.txt", base + "version/1/id/b%20"):
                    with self.assertRaises(HTTPError) as error:
                        urlopen(path)
                    with error.exception as response:
                        self.assertEqual(response.status, 404)
                        self.assertEqual(response.read(), (self.site / "404.html").read_bytes())
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(origin + "/private.txt", method="HEAD"))
                with error.exception as response:
                    self.assertEqual(response.status, 404)
                    self.assertEqual(response.read(), b"")
            finally:
                server.shutdown()
                worker.join()
