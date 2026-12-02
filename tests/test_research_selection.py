import csv
from hashlib import sha256
from io import StringIO
from types import SimpleNamespace
import unittest

import research_selection


class ResearchSelection(unittest.TestCase):
    def setUp(self):
        self.edition = SimpleNamespace(
            id="ed-0123456789abcdef0123", number=1, selector="1",
            issued="2026-11-20", version_doi=None,
        )

    def test_stable_results_and_matching_exports(self):
        rows = [
            {"id": "b", "label": "=1+1", "url": "/id/b"},
            {"id": "A", "label": "Érard", "url": "/id/A"},
        ]
        filters = {"q": "Érard"}
        manifest, items, csv_file = research_selection.bundle(self.edition, "records", filters, rows)
        self.assertEqual((manifest, items, csv_file),
                         research_selection.bundle(self.edition, "records", filters, list(reversed(rows))))
        self.assertEqual(["A", "b"], [item["id"] for item in items])
        self.assertEqual("/version/1/id/b", items[-1]["url"])
        self.assertEqual(sha256(research_selection.canonical(items)).hexdigest(), manifest["result_sha256"])
        self.assertEqual(sha256(csv_file).hexdigest(), manifest["csv"]["sha256"])
        csv_items = list(csv.DictReader(StringIO(csv_file.decode("utf-8"))))
        self.assertEqual("Érard", csv_items[0]["label"])
        self.assertEqual("'=1+1", csv_items[1]["label"])
        self.assertEqual("=1+1", items[1]["label"])
        self.assertEqual({"csv", "json", "manifest"}, set(manifest["links"]))

    def test_evidence_pinning_precedes_checksum(self):
        events = [{"id": "6015862", "statements": [{"evidence": ["/api/v1/evidence/abc-123"]}]}]
        manifest, items, _ = research_selection.bundle(self.edition, "events", {}, events)
        self.assertEqual("/version/1/api/v1/evidence/abc-123", items[0]["statements"][0]["evidence"][0])
        self.assertEqual(sha256(research_selection.canonical(items)).hexdigest(), manifest["result_sha256"])
