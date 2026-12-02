"""Test local Pages inventory and the HTTP delivery check at a project path."""
from functools import partial
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import unittest

from build_static_site import detach
from ops.check_codeberg_pages import check_delivery, measure
from portable_records import PortableRecords, digest
from static_routes import generate
from test_portable_records import fixture


class PagesFiles(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class CodebergPagesChecks(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.host = Path(temp.name)
        self.root = self.host / "open-musixplora"
        edition = {"number": 1, "id": "ed-" + "1" * 20, "issued": "2026-11-20"}
        generate(self.root, edition)
        self.version = self.root / "version" / "1"
        self.version.mkdir(parents=True)
        index = fixture(self.version)
        payload = json.loads(index.read_bytes())
        index.write_text(json.dumps(dict(payload, metadata={})))
        self.pin = digest(index.read_bytes())
        with PortableRecords(index) as source:
            detach(source, self.version / "blocks")
        (self.version / "site.json").write_text(json.dumps({"edition": edition, "preview": True}))
        (self.version / "discovery").mkdir()
        (self.version / "discovery/index.json").write_text("{}")
        for name in ("index.html", "record.html", "catalogue.mjs", "record-site.mjs", "native-record-links.js"):
            (self.version / name).write_text("\n")

    def test_inventory_counts_tree_and_uses_the_supplied_limit(self):
        expected = sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(measure(self.root, expected)["site_bytes"], expected)
        with self.assertRaisesRegex(ValueError, "above the specified"):
            measure(self.root, expected - 1)
        (self.root / "outside").symlink_to(self.version / "site.json")
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            measure(self.root)

    def test_static_delivery_preserves_exact_id_and_requires_custom_404_if_requested(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(PagesFiles, directory=str(self.host))) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}/open-musixplora/"
                report = check_delivery(self.root, base, 1, self.pin, "b ")
                self.assertEqual(report["verified_record"], "b ")
                self.assertTrue(report["record_url"].endswith("?lang=en&id=b+"))
                with self.assertRaisesRegex(ValueError, "differs from the local build"):
                    check_delivery(self.root, base, 1, self.pin, "b ", check_404=True)
            finally:
                server.shutdown()
                worker.join()
