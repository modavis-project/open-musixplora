from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urljoin

from catalogue import ORIGIN
from portable_documentation import export_static, resolver


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.hrefs = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag in {"a", "link"}:
            self.hrefs.append(dict(attrs)["href"])


class PortableDocumentationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.edition = Path(temp.name) / "project/version/1"
        for filename in (
            "catalogue.css", "index.html", "record.html", "citation-de.html", "citation-en.html",
            "imprint-de.html", "imprint-en.html", "privacy-de.html", "privacy-en.html", "ontology-profile.json",
            "guides/en/offline-data.html", "guides/de/offline-data.html",
            "data/cidoc-crm/4013925.ttl", "data/modon/4013925.jsonld",
        ):
            path = self.edition / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        desc = {
            "edition": {"number": 1, "id": "ed-" + "1" * 20, "issued": "2026-11-20"},
            "coverage": {"original_ids": 3, "vocabulary_concepts": 2, "base_record_status": {"master": 3},
                         "supplement_only_ids": 0},
            "components": {"base_catalogue": {}, "place_retrieval": {"counts": {},
                           "manifest": ORIGIN + "/version/1/downloads/place-snapshot-manifest.json"}},
            "url": ORIGIN + "/version/1/api/v1/edition-description",
        }
        (self.edition / "edition-description.json").write_text(json.dumps(desc))
        self.doc = self.edition / "documentation"

    def test_nested_docs_are_script_free_and_link_to_the_edition(self):
        export_static(self.edition, preview=True)
        pages = list(self.doc.rglob("*.html"))
        self.assertEqual(len(pages), 26)
        for page in pages:
            html = page.read_text()
            self.assertNotIn("<script", html)
            self.assertRegex(html, r"Simulated URL|Simulierte URL")
            for link in Links(html).hrefs:
                if link.startswith(("https://", "http://")):
                    continue
                location = "https://pages.example.org/project/version/1/documentation/" + str(page.relative_to(self.doc))
                self.assertTrue(urljoin(location, link).startswith("https://pages.example.org/project/"), link)
        english = (self.doc / "en/handbook.html").read_text()
        self.assertEqual(english.count('class="doc-book-chapter"'), 11)
        self.assertIn("live service", english)
        self.assertIn(ORIGIN + "/version/1/api/v1/entities/s4164/relationships", english)
        self.assertIn("../../data/cidoc-crm/4013925.ttl", english)
        self.assertIn("../../record.html?lang=en&amp;evidence=6a65fa28ae977afe23c1c322-19527", english)
        self.assertIn('href="../de/handbuch.html" lang="de"', english)
        self.assertIn("https://modavis-project.github.io/open-musixplora/version/1/record.html?lang=en&amp;id=4013925", english)
        self.assertIn("ordinary HTTP GET request", english)
        self.assertNotIn("Public deployment to GitHub Pages is pending", english)
        self.assertIn("download the complete component ZIP", english)
        self.assertIn("records-0011.zip/container/records/e1/4013925.json", english)
        self.assertIn("EDITION-1-NAVIGATOR.md", english)
        self.assertIn("EDITION-1-FILES.json", english)
        self.assertIn("person_profile", english)
        for filename in ("en/handbook.html", "de/handbuch.html"):
            rendered = (self.doc / filename).read_text()
            self.assertIn("https://navigator.modavis.org/people/JWV0-52K9-9", rendered)
            self.assertIn("https://w3id.org/modavis/entity/456H-7DSA-A", rendered)
        self.assertIn("openMusiXplora exchange profile 1.0.0", english)
        self.assertIn("MODAVIS Ontology Network (MODAVIS-ON) 0.1.0", english)
        self.assertIn("all assertions mapped by their respective profiles", english)
        self.assertIn("Schema.org record description in JSON-LD", english)
        self.assertIn("/api/v1/entities/4013925/ontology?limit=25", english)

    def test_links_preserve_significant_characters_and_older_editions(self):
        export_static(self.edition)
        self.assertNotIn("Simulated URL", (self.doc / "en/index.html").read_text())
        resolve = resolver(self.doc / "de", 1, "de")
        self.assertEqual(resolve("/version/1/id/c0132%20"),
                         ("../../record.html?lang=de&id=c0132+", False))
        self.assertEqual(resolve("/version/1/de/vocab/work-form/3.1."),
                         ("../../index.html?lang=de&view=vocabulary&concept=%2Fvocab%2Fwork-form%2F3.1.", False))
        self.assertEqual(resolve("/version/2/id/c0132%20"), (ORIGIN + "/version/2/id/c0132%20", True))
        self.assertEqual(resolve("https://example.org/reference"), ("https://example.org/reference", False))
