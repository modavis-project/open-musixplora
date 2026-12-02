"""Coverage uses complete edition statements and one selection across all representations."""

import csv
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import activity_selection as activity
from build_release import SCHEMA, pack
from catalogue import Catalogue
from discovery import build
from editions import Edition, selected
import selection_coverage as coverage
import snapshot_access


SOURCE = "/api/v1/evidence/face-{}"
PERSON = {"id": "s4164", "type": "Person", "label": "Johann Heinrich Silbermann"}
EVENT = {"id": "6012425", "type": "Event", "label": "Herstellung · Straßburg · 1760", "url": "/id/6012425"}
PLACE = {"id": "20001", "type": "Place", "label": "Straßburg", "url": "/id/20001"}
CONFLICT = {"id": "20002", "type": "Place", "label": "Bremen", "url": "/id/20002"}
PARTIAL = {"id": "6012426", "type": "Event", "label": "Herstellung · Paris", "url": "/id/6012426"}
REF = {"id": "ref", "type": "Person", "label": "A reference only"}


def term(code, *, scheme="contribution-role", form="action"):
    return {"scheme": "musixplora:" + scheme, "code": code, "matched_as": [form]}


def day(kind, value, earliest, latest=None):
    return {"type": kind, "source_value": value, "earliest": earliest, "latest": latest, "evidence": [SOURCE.format(1)]}


def event(place, dates):
    return {"type": "event_statement", "source_role": "Herstellung", "place_label": place, "dates": dates,
            "controlled_term": term("04."), "evidence": [SOURCE.format(1)]}


def relation(subject, target, controlled_term, evidence):
    return {"subject": subject, "object": target, "type": "contribution", "direction": "outgoing",
            "controlled_term": controlled_term, "evidence": [SOURCE.format(evidence)]}


class SelectionCoverageTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        root = Path(temp)
        self.edition = Edition(id="ed-0123456789abcdef0123", root=root, public_data=root,
                               vocabulary=Path(activity.__file__).with_name("vocabulary-data.json"),
                               base="mxp-test", supplement="ps-test", fingerprints={}, number=1, issued="2026-11-20")
        self.enterContext(selected(self.edition))
        role = {"code": "3.", "scheme": "musixplora:place-role"}
        birth = {"label": "Bremen", "controlled_term": {**role, "code": "1."}, "evidence": [SOURCE.format(5)]}
        direct = {"label": "Straßburg", "controlled_term": role, "evidence": [SOURCE.format(6)]}
        claim = event("Straßburg", [day("start_in_source", "1760", "1760-01-01", "1760-12-31"),
                                    day("end_in_source", "1775", "1775-01-01", "1775-12-31")])
        partial = {**event("Paris", [day("start_in_source", "nach 1770", "1770-01-01")]),
                   "evidence": [SOURCE.format(1), "/api/v1/evidence/editorial-0123456789abcdef01234567"]}
        coordinate = {"type": "coordinates", "latitude": 48.58, "longitude": 7.75, "evidence": [SOURCE.format(7)]}
        records = [
            ({**PERSON, "places": [birth], "places_count": 2, "dates": [], "dates_count": 1}, "master"),
            ({**REF, "dates": []}, "reference_only"),
            ({**EVENT, "facts": [], "facts_count": 1}, "master"),
            ({**PARTIAL, "facts": [partial]}, "master"),
            ({**PLACE, "facts": [coordinate]}, "master"),
            ({**CONFLICT, "facts": [{**coordinate, "latitude": 53.08, "longitude": 8.8}]}, "master"),
        ]
        pk = PERSON["id"]
        statements = [(pk, 0, {"category": "place", **birth}), (pk, 1, {"category": "place", **direct}),
                      (pk, 2, {"category": "date", **day("birth", "1727", "1727-01-01")}),
                      (EVENT["id"], 0, {"category": "fact", **claim})]
        relationships = [
            (pk, 0, relation(PERSON, EVENT, term("04.", form="actor"), 3)),
            (pk, 1, relation(PERSON, PARTIAL, term("04.", form="actor"), 3)),
            (EVENT["id"], 0, relation(EVENT, PLACE, term("21.03."), 4)),
            (EVENT["id"], 1, relation(EVENT, CONFLICT, term("21.03."), 4)),
        ]
        with closing(sqlite3.connect(root / "catalogue.sqlite")) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO meta VALUES ('release','mxp-test')")
            db.executemany("INSERT INTO entities VALUES (?,?,?,?,?)", (
                (profile["id"], profile["type"], profile["label"], status, pack(profile)) for profile, status in records
            ))
            db.execute("INSERT INTO term_usage VALUES (?,'music_occupation',?)", (pk, activity.OCCUPATION))
            for kind, items in (("relationships", relationships), ("statements", statements)):
                db.executemany("INSERT INTO items VALUES (?,?,?,?)", ((ident, kind, seq, pack(item)) for ident, seq, item in items))
            db.execute("INSERT INTO items VALUES (?,?,?,?)", (pk, "evidence", 0, pack({})))
        build(root)
        self.cat = Catalogue(root)
        snapshot = {
            "version": "ps-test", "catalogue_release": "mxp-test", "places": {PLACE["id"]: {
                "label": PLACE["label"], "role_groups": [{
                    "source_code": "3.1.", "concept_id": "/vocab/place-role/3.1.",
                    "labels": {"en": "principal place of activity", "de": "Hauptwirkungsort"},
                    "members": [{"id": pk, "catalogue_status": "master", "label": PERSON["label"]},
                                {"id": "snap001", "catalogue_status": "unresolved", "label": "A July name"}],
                }], "coordinates": [{"source_id": PLACE["id"], **coordinate},
                                     {"source_id": "other", **coordinate, "latitude": 50.0}],
            }},
        }
        self.enterContext(patch.object(snapshot_access, "snapshot", return_value=snapshot))

    def test_activity_preserves_undated_places_and_independent_event_claims(self):
        result = activity.result(self.cat, self.edition, {})
        counts = result["coverage"]
        self.assertEqual(counts["selected_people"], 1)
        self.assertEqual(counts["people_with_matching_rows"], 1)
        self.assertEqual(counts["dates"], {"bounded": 2, "partial": 1, "undated": 3})
        self.assertEqual(counts["layers"], {"catalogue": 1, "july": 1, "events": 3, "editorial": 1})
        observed = {(row["kind"], row["place_label"]): row for row in result["items"]}
        self.assertNotIn(("activity_place_statement", "Bremen"), observed)
        self.assertEqual(observed[("event_place_link", "Bremen")]["dates"], [])
        self.assertEqual(observed[("event_place_link", "Straßburg")]["dates"][1]["source_value"], "1775")
        self.assertEqual(observed[("place_retrieval_membership", "Straßburg")]["coordinates"][0]["lat"], 48.58)
        self.assertEqual(counts["mapped_rows"], 3)
        self.assertIn("/version/1/api/v1/evidence/face-3", observed[("event_place_statement", "Straßburg")]["evidence"])
        self.assertEqual(len(list(csv.DictReader(io.StringIO(activity.csv_file(result).decode())))), len(result["items"]))

    def test_same_filters_bind_page_table_map_and_csv(self):
        query = {"person": "s4164", "layer": "events", "date_status": "bounded", "year_from": "1760", "year_to": "1760"}
        result = activity.result(self.cat, self.edition, query)
        self.assertEqual(result["coverage"]["rows"], 2)
        self.assertEqual(result["coverage"]["mapped_rows"], 1)
        self.assertEqual({row["event"] for row in result["items"]}, {"6012425"})
        self.assertIn("year_from=1760", result["links"]["csv"])
        page = activity.page("de", self.cat, self.edition, query)
        self.assertIn("Wo waren Orgelbauer tätig?", page)
        self.assertIn("Karte der überlieferten Koordinaten", page)
        self.assertIn("/version/1/de/id/6012425", page)
        self.assertIn("/version/1/de/evidence/face-3", page)
        self.assertIn("date_match=within&amp;format=csv", page)
        self.assertNotIn("Bremen", page)
        no_data = activity.result(self.cat, self.edition, {**query, "person": "S4164"})
        self.assertEqual(no_data["coverage"]["rows"], 0)
        self.assertIn("place_role", activity.csv_file(no_data).decode())

    def test_catalogue_coverage_counts_selected_records_beyond_the_page(self):
        query = {"type": "Person", "release": "mxp-test", "cursor": "2", "limit": "1"}
        result = coverage.catalogue(self.cat, self.edition, query)
        self.assertEqual(result["record_total"], 2)
        self.assertEqual(result["filters"], {"type": "Person", "release": "mxp-test"})
        observed = result["coverage"]
        self.assertEqual(observed["profile_dates"], {"bounded": 0, "partial": 1, "undated": 1})
        self.assertEqual(observed["records_with"]["relationships"], 1)
        self.assertEqual(observed["record_statuses"], {"master": 1, "reference_only": 1})
        marker = coverage.mount("en", self.edition, result["filters"], total=2)
        self.assertIn('/version/1/api/v1/selection-coverage?', marker)
        self.assertIn('role="status"', marker)
        self.assertIn("Narrow the search", coverage.mount("en", self.edition, {}, total=20_001))

    def test_date_states_distinguish_precision_and_bound_availability(self):
        self.assertEqual(activity.date_state([day("start_in_source", "1760", "1760-01-01", "1760-12-31")]), "bounded")
        self.assertEqual(activity.date_state([{"source_value": "nach 1760"}]), "partial")
        self.assertEqual(activity.date_state([{}]), "undated")
        with self.assertRaisesRegex(ValueError, "range"):
            activity.normalize({"year_from": "1775", "year_to": "1760"})


if __name__ == "__main__":
    unittest.main()
