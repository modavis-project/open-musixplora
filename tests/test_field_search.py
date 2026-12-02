from contextlib import closing
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from build_release import SCHEMA, pack
import field_search


class FieldSearchTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database = Path(directory.name) / "catalogue.sqlite"
        self.cat = SimpleNamespace(db=database, release="mxp-example", evidence_categories={})
        self.edition = SimpleNamespace(base=self.cat.release, selector="1", number=1, id="ed-example")
        with closing(sqlite3.connect(database)) as db, db:
            db.executescript(SCHEMA)
            self.add_record(db, "s4164", "Johann Heinrich Silbermann", ["Johann Heinrich", "Jean Henri"],
                            "Silbermann", "Straßburg", "3.1.")
            self.add_record(db, "s2", "Johann Silbermänn", ["Johann"], "Silbermänn", "Leipzig", "3.")
            self.add_record(db, "b1", "Johann Sebastian Bach", ["Johann Sebastian"], "Bach", "Leipzig", "9.")
            self.add_record(db, "non-person", "Johann Silbermann", ["Johann"], "Silbermann", "Straßburg", "3.",
                            family="Organization")
            self.add_record(db, "late", "Late source wording", ["Autre"], "Late", "Paris [historique]", "1.",
                            preview=False)

    @staticmethod
    def add_record(db, identifier, label, given_names, family_name, place, code, *, family="Person", preview=True):
        names = [
            {"component": "given_name", "value": value, "evidence": ["/api/v1/evidence/aa-0"]}
            for value in given_names
        ] + [{"component": "family_name", "value": family_name, "evidence": ["/api/v1/evidence/aa-1"]}]
        places = [{
            "label": place, "evidence": ["/api/v1/evidence/aa-2"],
            "controlled_term": {"scheme": "musixplora:place-role", "code": code}, "source_role": "Original",
        }]
        profile = {"id": identifier, "label": label, "type": family, "names": names, "places": places if preview else []}
        if not preview:
            profile["places_count"] = len(places)
            db.execute("insert into items values(?,?,?,?)",
                       (identifier, "statements", 0, pack({"category": "place", **places[0]})))
        db.execute("insert into entities values(?,?,?,?,?)", (identifier, family, label, "master", pack(profile)))

    def check(self, query, *expected):
        result = field_search.result(self.cat, self.edition, query)
        self.assertEqual([item["id"] for item in result["items"]], list(expected))
        return result

    def test_same_person_source_wording_and_evidence(self):
        self.check(field_search.EXAMPLE, "s4164")
        data = self.check({"field1": "name", "value1": "JEAN HENRI", "field2": "activity_place",
                           "value2": "STRASSBURG"}, "s4164")
        match = data["items"][0]["matches"][1]
        self.assertEqual(match["assertions"][0]["value"], "Straßburg")
        self.assertEqual(match["assertions"][0]["evidence"], ["/version/1/api/v1/evidence/aa-2"])

    def test_boolean_roles_pagination_and_literal_patterns(self):
        query = {"field1": "family_name", "value1": "Silber%", "op2": "or", "field2": "family_name",
                 "value2": "Bach", "op3": "not", "field3": "death_place", "value3": "Leipzig"}
        self.check(query, "s2", "s4164")
        data = self.check({**query, "limit": "1"}, "s2")
        self.assertEqual(data["total"], 2)
        self.assertIn("cursor=1", data["next"])
        self.check({**query, "limit": "1", "cursor": "1"}, "s4164")
        self.check({"field1": "family_name", "value1": "Silberm_nn"}, "s2", "s4164")
        self.check({"field1": "birth_place", "value1": "Paris [hist*"}, "late")

    def test_no_wildcard_only_pattern_or_unknown_field(self):
        for field, value in (("place", "**%"), ("table", "Leipzig"), ("name", "Silb%%%%%"), ("name", "Bach\0")):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.check({"field1": field, "value1": value})
        self.check({})

    def test_page_links_are_pinned_and_writing_is_original(self):
        html = field_search.page("de", self.cat, self.edition, field_search.EXAMPLE)
        for text in ('action="/version/1/de/search/fields"', 'href="/version/1/de/evidence/aa-2"',
                     'href="/version/1/de/id/s4164"', "Straßburg", "Ergebnisse als JSON"):
            self.assertIn(text, html)
