"""Exercise person classification, temporal uncertainty and affiliation boundaries."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from build_release import SCHEMA, pack
from catalogue import Catalogue
import cohort_overview as cohort
from discovery import build
from editions import Edition, selected
from ops.prepare_birth_privacy import mask_person, omitted_evidence


ROOT = Path(__file__).resolve().parents[1]
SOURCE = "/api/v1/evidence/face-1"
BASS = {"type": "music_occupation", "value": "Kontrabassist", "controlled_term": {
    "scheme": "musixplora:music-occupation", "code": "02.03.04.", "label": "Kontrabassist"},
    "evidence": [SOURCE]}
TUBA = {"type": "music_occupation", "value": "Tubist", "controlled_term": {
    "scheme": "musixplora:music-occupation", "code": "02.01.09.", "label": "Tubist"},
    "evidence": [SOURCE]}


def statement(kind, value, earliest=None, latest=None):
    return {"category": "date", "type": kind, "source_value": value,
            "earliest": earliest, "latest": latest, "evidence": [SOURCE]}


class CohortOverviewTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.edition = Edition(id="ed-0123456789abcdef0123", number=1, base="mxp-test",
                               supplement="ps-test", fingerprints={}, root=directory,
                               public_data=directory, vocabulary=ROOT / "vocabulary-data.json")
        self.enterContext(selected(self.edition))
        born = statement("birth", "1803", "1803-01-01", "1803-12-31")
        died = statement("death", "1865 März 17", "1865-03-17", "1865-03-17")
        died.update(value="1865-03-17", precision="day")
        first = statement("first_mention", "etwa 1826", "1825-01-01", "1827-12-31")
        last = statement("last_mention", "vor 1858", latest="1857-12-31")
        roles = [("a001", "Example Alpha", "master", [BASS, BASS], [born, died, first, last]),
                 ("a002", "Example Beta", "master", [TUBA, BASS], [first, died]),
                 ("a003", "Example Gamma", "reference_only", [TUBA], [])]
        with closing(sqlite3.connect(directory / "catalogue.sqlite")) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO meta VALUES ('release','mxp-test')")
            for ident, label, status, groups, dates in roles:
                profile = {"id": ident, "type": "Person", "label": label, "classifications": [],
                           "classifications_count": len(groups), "dates": [], "dates_count": len(dates)}
                db.execute("INSERT INTO entities VALUES (?,?,?,?,?)", (ident, "Person", label, status, pack(profile)))
                rows = [{"category": "classification", **row} for row in groups] + dates
                db.executemany("INSERT INTO items VALUES (?,'statements',?,?)",
                               [(ident, i, pack(row)) for i, row in enumerate(rows)])
            org = {"id": "3001", "type": "Organization", "label": "Example Opera"}
            db.execute("INSERT INTO entities VALUES (?,'Organization',?,'master',?)",
                       (org["id"], org["label"], pack(org)))
            for index, (ident, code) in enumerate((("a001", "15"), ("a001", "32"), ("a002", "8"))):
                row = {"type": "relationship", "subject": org,
                       "object": {"id": ident, "type": "Person", "url": "/id/" + ident},
                       "controlled_term": {"code": code, "scheme": "musixplora:relationship-type"},
                       "evidence": [SOURCE]}
                db.execute("INSERT INTO items VALUES (?,'relationships',?,?)", (org["id"], index, pack(row)))
        build(directory)
        self.cat = Catalogue(directory)

    def result(self, **query):
        return cohort.result(self.cat, self.edition, {"release": self.cat.release, **query})

    def test_complete_public_statements_and_exact_counts(self):
        result = self.result(q="Example", limit=1)
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["coverage"], {"dates": 2, "lifetime": 1, "documented_activity": 0})
        self.assertEqual(result["year_extent"], [1803, 1865])
        self.assertEqual(result["periods"][-1], {"from": 1860, "to": 1865, "lifetime": 1, "documented_activity": 0})
        self.assertEqual(result["periods"], self.result(q="Example", cursor=1, limit=1)["periods"])
        self.assertEqual(result["items"][0]["id"], "a001")
        self.assertEqual(result["items"][0]["spans"]["lifetime"]["start"], ["1803-01-01", "1803-12-31"])
        self.assertIsNone(result["items"][0]["spans"]["documented_activity"])
        self.assertEqual(result["items"][0]["dates"][-1]["source_value"], "vor 1858")
        self.assertEqual(result["items"][0]["dates"][-1]["evidence"], ["/version/1/api/v1/evidence/face-1"])
        self.assertIn("cursor=1", result["next"])
        dist = result["groups"]["music_occupation"]
        self.assertEqual({item["value"]: item["count"] for item in dist}, {
            "/vocab/music-occupation/02.03.04.": 2, "/vocab/music-occupation/02.01.09.": 2})
        self.assertEqual(self.result(q="Alpha")["total"], 1)

    def test_institution_and_distinct_evidence_per_person(self):
        result = self.result(institution="3001")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["institution"]["label"], "Example Opera")
        self.assertEqual(result["items"][0]["affiliation_evidence"], ["/version/1/api/v1/evidence/face-1"])
        with self.assertRaises(KeyError):
            self.result(institution="a001")
        self.assertEqual(self.result(institution="3001", q="Beta")["total"], 0)

    def test_intersect_and_compare_on_one_edition_axis(self):
        bass, tuba = "/vocab/music-occupation/02.03.04.", "/vocab/music-occupation/02.01.09."
        filters = {"compare_group": "music_occupation", "compare_a": bass, "compare_b": tuba}
        result = self.result(**filters)
        groups = result["comparison"]["cohorts"]
        self.assertEqual([group["total"] for group in groups], [2, 2])
        self.assertEqual([group["labels"]["en"] for group in groups], ["double bass player", "tuba player"])
        self.assertEqual([{r["id"] for r in group["items"]} for group in groups], [{"a001", "a002"}, {"a002", "a003"}])
        self.assertEqual([(x["from"], x["to"]) for x in groups[0]["periods"]],
                         [(x["from"], x["to"]) for x in groups[1]["periods"]])
        self.assertEqual(groups[1]["periods"][0]["lifetime"], 0)
        self.assertEqual(self.result(group="music_occupation", value=tuba, q="Alpha")["total"], 0)
        page = cohort.page("de", self.cat, self.edition, {"release": self.cat.release, **filters})
        self.assertEqual(page.count('data-cohort-timeline='), 2)
        self.assertIn("Beide Gruppen verwenden dieselbe Zeitachse.", page)
        self.assertIn("Mögliche zeitliche Überschneidung", page)
        self.assertIn("/version/1/de/evidence/face-1", page)

    def test_caps_and_invalid_groups_do_not_publish_partial_counts(self):
        with patch.object(cohort, "COHORT_LIMIT", 2):
            result = self.result()
        self.assertTrue(result["exceeds_limit"])
        self.assertEqual(result["total"], 3)
        self.assertIsNone(result["coverage"])
        self.assertEqual(result["periods"], [])
        self.assertIsNone(result["next"])
        with self.assertRaises(ValueError):
            self.result(group="music_occupation")

    def test_anniversaries_require_distinct_exact_published_dates(self):
        self.assertEqual({item["id"] for item in self.result(anniversary="03-17")["items"]}, {"a001", "a002"})
        self.assertEqual(self.result(anniversary="01-01")["total"], 0)
        self.assertEqual(self.result(anniversary="03-17", anniversary_event="birth")["total"], 0)
        self.assertEqual(self.result(anniversary="03-17", anniversary_event="death", q="Beta")["total"], 1)
        self.assertEqual(self.result(anniversary="03-17", institution="3001")["total"], 1)
        self.assertEqual(self.result(anniversary="02-29")["total"], 0)
        with self.assertRaises(ValueError):
            self.result(anniversary="02-30")
        with self.assertRaises(ValueError):
            self.result(anniversary_event="birth")
        doubtful = {**statement("birth", "estimated", "1800-03-17", "1800-03-17"),
                    "precision": "day", "value": "1800-03-17", "source_qualifier": "m"}
        self.assertIsNone(cohort._exact_anniversary(doubtful))
        for bound in ("earliest", "latest"):
            day = {**doubtful, "source_qualifier": None, bound: None}
            self.assertIsNone(cohort._exact_anniversary(day))

    def test_anniversary_does_not_restore_a_masked_published_birth(self):
        withheld = {**statement("birth", "1801 März 17", "1801-03-17", "1801-03-17"),
                    "value": "1801-03-17", "precision": "day", "evidence": ["/api/v1/evidence/withheld-birth"]}
        sections = {"statements": [withheld], "identifiers": [], "relationships": [],
                    "evidence": [{"id": "withheld-birth", "collection": "Person record"}]}
        self.assertEqual(cohort._exact_anniversary(withheld), "1801-03-17")
        with closing(sqlite3.connect(self.cat.db)) as db, db:
            profile = {"id": "a003", "type": "Person", "label": "Example Gamma", "dates": [withheld]}
            projected, safe = mask_person(profile, sections, omitted_evidence(sections), set())
            self.assertEqual(safe["statements"], [])
            self.assertEqual(safe["evidence"], [])
            db.execute("UPDATE entities SET profile=? WHERE id='a003'", (pack(projected),))
        result = self.result(q="Gamma", anniversary="03-17", anniversary_event="birth")
        self.assertEqual(result["items"], [])
