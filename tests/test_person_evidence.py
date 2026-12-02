"""Expose the evidence view from an actual numbered catalogue."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from catalogue import Catalogue
from editions import Registry
from ops.export_person_evidence import export
from ops.publication import bootstrap
from test_editions import bundle, running


class PersonEvidencePages(unittest.TestCase):
    def test_numbered_entry_and_public_assets(self):
        with TemporaryDirectory() as scratch:
            archive = Path(scratch)
            directory = bundle(archive, 1)
            cat = Catalogue(directory)
            bootstrap(archive, directory.name)
            with running(cat, Registry(cat, archive)) as get:
                response, _, page = get("/version/1/de/person-evidence")
                self.assertEqual(response, 200)
                self.assertIn(b'<h1>Quellen zu Personeneintr', page)
                self.assertIn(b'data-fingerprint="' + directory.name.encode() + b'"', page)
                self.assertIn(b'/version/1/de/person-evidence?a=s4223&amp;b=s4224', page)
                response, headers, script = get("/web/person-evidence/person-evidence.mjs")
                self.assertEqual(response, 200)
                self.assertIn("text/javascript", headers["Content-Type"])
                self.assertIn(b'./person-evidence-model.mjs', script)
                self.assertEqual(get("/web/person-evidence/search.js")[0], 404)
                response, _, person = get("/version/1/en/id/A%20b")
                self.assertEqual(response, 200)
                self.assertIn(b"/version/1/en/person-evidence?a=A+b", person)

    def test_edge_export_keeps_numbered_urls(self):
        edition = {"id": "ed-" + "1" * 20, "number": 1}
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            self.assertEqual(len(export(edition, root)), 20)
            body = (root / "website/en.html").read_text()
            self.assertIn('action="/version/1/en/person-evidence"', body)
            self.assertIn('src="/web/person-evidence/person-evidence.mjs"', body)
            self.assertIn('href="/version/1/de/person-evidence"', body)
            self.assertEqual(len((root / "website-SHA256SUMS").read_text().splitlines()), 7)
