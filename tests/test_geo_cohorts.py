from contextlib import closing
import csv
from io import StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from build_release import SCHEMA, pack
from catalogue import Catalogue
from discovery import build
from editions import Edition, selected
import geo_cohorts


def profile(identifier, label, kind, **extra):
    return {"id": identifier, "label": label, "type": kind, "url": "/id/" + identifier, **extra}


class GeographyTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.edition = Edition(id="ed-" + "5" * 20, root=root, public_data=root, number=1, issued="2026-11-20",
                               vocabulary=Path(geo_cohorts.__file__).with_name("vocabulary-data.json"),
                               base="mxp-test", supplement="ps-test", fingerprints={})
        self.enterContext(selected(self.edition))
        teacher = profile("h3098", "Hause", "Person")
        linked = {"label": "München", "controlled_term": {"scheme": "musixplora:place-role", "code": "3."},
                  "evidence": ["/api/v1/evidence/face-1"]}
        dates = [{"type": "first_mention", "value": "1842", "earliest": "1842-01-01", "latest": "1842-12-31",
                  "evidence": ["/api/v1/evidence/face-2"]},
                 {"type": "last_mention", "value": "1862", "earliest": "1862-01-01", "latest": "1862-12-31"}]
        pupil = profile("a", "First pupil", "Person", places=[linked, {**linked, "label": "Neustadt"}], dates=dates)
        next_pupil = profile("b", "Next pupil", "Person", places=[linked])
        place = profile("p", "München", "Place", facts=[
            {"type": "coordinates", "latitude": 48.1, "longitude": 11.6, "evidence": ["/api/v1/evidence/face-3"]}
        ])
        other = [profile(key, "Neustadt", "Place") for key in ("N", "n")]
        excluded = profile("unrelated", "Unrelated record", "Person")
        with closing(sqlite3.connect(root / "catalogue.sqlite")) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO meta VALUES ('release', 'mxp-test')")
            db.executemany("INSERT INTO entities VALUES (?, ?, ?, 'master', ?)",
                           ((row["id"], row["type"], row["label"], pack(row))
                            for row in (teacher, pupil, next_pupil, place, excluded, *other)))
            for i, (subject, obj, code) in enumerate(((teacher, pupil, "6"), (pupil, next_pupil, "6"),
                                                      (next_pupil, teacher, "6"), (teacher, excluded, "7"))):
                edge = {"type": "relationship", "direction": "outgoing", "subject": subject, "object": obj,
                        "controlled_term": {"scheme": "musixplora:relationship-type", "code": code},
                        "evidence": ["/api/v1/evidence/face-4"]}
                db.execute("INSERT INTO items VALUES (?, 'relationships', ?, ?)", (subject["id"], i, pack(edge)))
        build(root)
        self.cat = Catalogue(root)
        self.enterContext(patch.object(geo_cohorts.places, "snapshot", return_value={"places": {}}))
        self.enterContext(patch.object(geo_cohorts.places, "attestations", return_value=[]))

    def test_generations_are_directional_and_geo_comparison_retains_sources(self):
        result = geo_cohorts.result(self.cat, self.edition, {"teacher": "h3098", "period_a": "1847-1850",
                                                           "period_b": "1900-1910"})
        self.assertEqual(result["selected_people"], 2)
        first, second = result["groups"]
        self.assertEqual(first["counts"], {"people_with_observations": 1, "observations": 2, "mapped_observations": 1})
        self.assertFalse(second["items"])
        munich, ambiguous = first["items"]
        self.assertEqual(munich["binding"], "unique_label")
        self.assertEqual(munich["coordinate"]["lat"], 48.1)
        self.assertEqual(munich["date_evidence"][0]["evidence"], ["/version/1/api/v1/evidence/face-2"])
        self.assertEqual(munich["lineage"]["parents"][0]["evidence"], ["/version/1/api/v1/evidence/face-4"])
        self.assertEqual(ambiguous["binding"], "unmatched_label")
        self.assertIsNone(ambiguous["coordinate"])
        csv_rows = list(csv.DictReader(StringIO(geo_cohorts.csv_file(result).decode())))
        self.assertEqual(len(csv_rows), 2)
        self.assertEqual(csv_rows[0]["period"], "1847-1850")

    def test_map_scope_and_linked_only_have_explicit_semantics(self):
        result = geo_cohorts.result(self.cat, self.edition, {"teacher": "h3098", "region": "bavaria", "generation": "1"})
        self.assertEqual(result["groups"][0]["counts"]["mapped_observations"], 1)
        self.assertEqual(result["region_exclusions"]["unlocated"], 1)
        html = geo_cohorts.page("de", self.cat, self.edition, {"teacher": "h3098", "generation": "1"})
        self.assertIn("data-map-extent=", html)
        self.assertIn("/version/1/de/evidence/face-4", html)
        self.assertIn("Neustadt", html)
        result = geo_cohorts.result(self.cat, self.edition, {"teacher": "h3098", "binding": "linked"})
        self.assertFalse(result["groups"][0]["items"])
        with self.assertRaises(ValueError):
            geo_cohorts.normalize({"period_a": "1890-1860"})

    def test_combined_filters_bound_the_intersection(self):
        with patch.object(geo_cohorts, "LIMIT", 1):
            result = geo_cohorts.result(self.cat, self.edition, {"q": "pupil", "person": "a"})
        self.assertEqual(result["selected_people"], 1)
        self.assertEqual({row["person"] for row in result["groups"][0]["items"]}, {"a"})

    def test_filters_expose_active_periods_teaching_and_role_combinations(self):
        base = geo_cohorts._form("en", "/en/search/geography", geo_cohorts.normalize({}))
        self.assertIn('id="geography-periods">', base)
        self.assertIn('id="geography-teaching">', base)
        html = geo_cohorts.page("en", self.cat, self.edition, {
            "teacher": "h3098", "period_a": "1847-1850", "geo_role": "1.,3.",
        })
        self.assertIn('id="geography-periods" open>', html)
        self.assertIn('id="geography-teaching" open>', html)
        self.assertIn('<option value="1.,3." selected>', html)
        self.assertIn('name="period_a" value="1847-1850"', html)
        self.assertIn('href="/version/1/api/v1/geography?', html)
