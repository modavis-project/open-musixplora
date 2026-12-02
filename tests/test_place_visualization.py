import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import place_visualization


def sample():
    activity = {
        "source_code": "3.",
        "labels": {"en": "place of activity", "de": "Wirkungsort"},
        "members": [{"label": "Member label omitted in the chart"}] * 2,
    }
    principal = {
        "source_code": "3.1.",
        "labels": {"en": "principal place of activity", "de": "Hauptwirkungsort"},
        "members": [{"label": "Member label omitted in the chart"}],
    }
    return {
        "places": {
            "1001": {"label": "A & B", "role_groups": [activity, principal]},
            "1002": {"label": "C", "role_groups": [activity]},
            "1003": {"label": "D", "role_groups": []},
        }
    }


class PlaceVisualizationTests(unittest.TestCase):
    def test_counts_exact_source_roles_by_place_without_member_details(self):
        activity, principal = list(place_visualization.compare(sample()))
        self.assertEqual((activity[0], activity[2]), ("3.", [("1001", "A & B", 2), ("1002", "C", 2)]))
        self.assertEqual((principal[0], principal[2]), ("3.1.", [("1001", "A & B", 1)]))

        chart = place_visualization.render(sample(), "de", lambda ident, role: f"/{ident}?role={role}")
        self.assertIn("4 Zuordnungen für 2 von 3 Orten", chart)
        self.assertIn("1 Zuordnung für 1 von 3 Orten", chart)
        self.assertIn('href="/1001?role=3.1.">A &amp; B</a>', chart)
        self.assertIn('max="2" value="2"', chart)
        self.assertNotIn("Member label", chart)
        self.assertNotIn('href="/1003?', chart)

    def test_portable_uses_existing_retained_zip_and_edition_local_routes(self):
        with TemporaryDirectory() as folder:
            edition = Path(folder) / "2"
            edition.mkdir()
            archive = edition / "place-snapshot.zip"
            with ZipFile(archive, "w") as output:
                output.writestr("place-snapshot/snapshot.json", json.dumps(sample()))
            original = archive.read_bytes()
            place_visualization.export_static(edition, preview=True)
            self.assertEqual(archive.read_bytes(), original)
            for lang in ("en", "de"):
                filename = f"place-visualization-{lang}.html"
                html = (edition / filename).read_text()
                self.assertIn(f"/version/2/{filename}", html)
                self.assertIn(f"record.html?lang={lang}&amp;id=1001#place-role-3.1.", html)
                self.assertIn('href="place-snapshot.zip" download', html)
                self.assertNotIn("Member label", html)
            for asset in place_visualization.ASSETS:
                self.assertTrue((edition / asset).is_file())
