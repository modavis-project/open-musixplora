from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
import zlib

from catalogue import opened
import structured_search as structured


EDITION_ID = "ed-6745c36ef4229a18872a"
CATALOGUE_ID = "mxp-structured-test"


def packed(value):
    return zlib.compress(json.dumps(value).encode())


def date_statement(role, first, last):
    return {"type": role, "earliest": first, "latest": last}


def property_statement(code, value):
    return {"type": "property", "controlled_term": {"scheme": structured.PROPERTY_SCHEME, "code": code},
            "value": value}


class StructuredSearchTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.base = self.directory / "catalogue.sqlite"
        with closing(sqlite3.connect(self.base)) as db, db:
            db.executescript("""
                CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
                CREATE TABLE entities(id TEXT PRIMARY KEY,type TEXT NOT NULL,status TEXT NOT NULL,profile BLOB NOT NULL);
                CREATE TABLE items(entity_id TEXT,kind TEXT,seq INTEGER,body BLOB,PRIMARY KEY(entity_id,kind,seq));
            """)
            db.execute("INSERT INTO meta VALUES ('release',?)", (CATALOGUE_ID,))
            self.profiles = (
                ("exact", "Person", "master", {"dates": [date_statement("birth", "1740-01-01", "1740-12-31")]}),
                ("approx", "Person", "master", {"dates": [date_statement("birth", "1730-01-01", "1750-12-31")]}),
                ("missing", "Person", "master", {"dates": [date_statement("death", "1800-01-01", "1800-12-31")]}),
                ("ref-only", "Person", "reference_only", {}),
                ("object", "Object", "master", {"facts": [property_statement("TAS", 52), property_statement("MAN", 2)]}),
                ("non-range", "Object", "master", {"facts": [property_statement("TAS", 48),
                                                              property_statement("TAS", 58),
                                                              property_statement("MAN", 2)]}),
                ("nonliteral", "Object", "master", {"facts": [property_statement("TAS", "50 or 52")]}),
                ("event", "Event", "master", {"facts": [{
                    "type": "event_statement", "controlled_term": {"scheme": structured.EVENT_SCHEME, "code": "04.",
                                                                     "matched_as": ["action"]},
                    "dates": [date_statement("start_in_source", "1800-01-01", "1810-12-31")],
                }]}),
            )
            db.executemany("INSERT INTO entities VALUES (?,?,?,?)",
                           ((key, family, status, packed(profile)) for key, family, status, profile in self.profiles))
            db.execute("INSERT INTO items VALUES ('event','relationships',0,?)", (
                packed({"type": "catalogue_link", "subject": {"id": "event", "type": "Event"},
                        "object": {"id": "object", "type": "Object"}}),
            ))
        self.index_directory = self.directory / EDITION_ID
        self.receipt = structured.build(self.base, self.index_directory, EDITION_ID)
        self.index = structured._verified(self.directory, EDITION_ID, CATALOGUE_ID)

    def ids(self, **query):
        # Use the same read-only connection and attachment as the release search.
        with opened(self.base) as db:
            structured.attach(db, self.index)
            rules, args = structured.conditions(query)
            sql = "SELECT c.id FROM entities c WHERE " + " AND ".join(rules) + " ORDER BY c.id"
            return [row[0] for row in db.execute(sql, args)]

    def test_date_modes_and_named_basis(self):
        self.assertEqual(self.ids(date_basis="birth", year_from="1740", year_to="1740"), ["exact"])
        self.assertEqual(self.ids(date_basis="birth", year_from="1740", year_to="1740", date_match="overlap"),
                         ["approx", "exact"])
        self.assertEqual(self.ids(date_basis="birth", date_match="unbounded"), ["missing", "ref-only"])
        self.assertEqual(self.ids(date_basis="death", date_match="bounded"), ["missing"])
        self.assertEqual(self.ids(date_basis="event_start", year_from="1805", date_match="overlap"), ["event"])
        self.assertEqual(self.ids(date_basis="manufacture", year_from="1805", date_match="overlap"), ["object"])

    def test_numeric_bounds_use_one_statement_and_intersect(self):
        self.assertEqual(self.ids(keys_min="50", keys_max="55", manuals_min="2", manuals_max="2"), ["object"])
        self.assertEqual(self.ids(date_basis="manufacture", date_match="bounded", registers_min="1"), [])

    def test_validation_and_edition_integrity(self):
        self.assertEqual(structured.filters({"date_basis": "birth", "year_from": "0001", "keys_min": "0"}),
                         {"date_basis": "birth", "year_from": "1", "date_match": "within", "keys_min": "0"})
        for query in ({"year_from": 1900}, {"date_basis": "birth", "date_match": "unbounded", "year_from": "1900"},
                      {"registers_min": "2", "registers_max": "1"}, {"date_basis": "birth", "year_to": "0"}):
            with self.assertRaises(ValueError):
                structured.filters(query)
        with self.assertRaisesRegex(ValueError, "descriptor"):
            structured._verified(self.directory, EDITION_ID, "mxp-other")
        with self.index.open("ab") as stream:
            stream.write(b"invalid")
        structured._verified.cache_clear()
        with self.assertRaisesRegex(ValueError, "descriptor"):
            structured._verified(self.directory, EDITION_ID, CATALOGUE_ID)
