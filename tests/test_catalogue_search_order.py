"""Verify person-first search across release types, source editions and page boundaries."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from catalogue import Catalogue, FAMILIES, search_filters
from discovery import build
import snapshot_access as places


class CatalogueOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        root = Path(cls.directory.name)
        with closing(sqlite3.connect(root / "catalogue.sqlite")) as db, db:
            db.executescript("""
                create table meta(key text primary key,value text);
                insert into meta values('release','search-test');
                create table entities(id text primary key,type text,label text,status text);
                create table entity_names(entity_id text,name text);
                create table term_usage(entity_id text,kind text,term text);
                create table authority(entity_id text,scheme text,value text);
                create table items(entity_id text,kind text,seq integer,body blob,primary key(entity_id,kind,seq));
            """)
            cards = [
                ("100", "Resource", "Silbermann paper"),
                ("101", "Resource", "Study"),
                ("200", "Event", "Silbermann lecture"),
                ("300", "Organization", "Silbermann Society"),
                ("400", "Entity", "Silbermann"),
                ("500", "Place", "Silbermann Creek"),
                ("a1", "Person", "Someone else"),
                ("a2", "Person", "Other spelling"),
                ("f1", "Person", "Gottfried Silbermann"),
                ("f2", "Person", "Andreas Silbermann"),
            ]
            db.executemany("insert into entities values(?,?,?,'master')", cards)
            db.execute("update entities set status='reference_only' where id='a1'")
            db.executemany(
                "insert into entity_names values(?,?)",
                [("a2", "Silbermann"), ("101", "Silbermann")],
            )
            db.executemany(
                "insert into term_usage values(?,?,?)",
                [
                    ("a1", "historical", "Silbermann"),
                    ("f1", "music-occupation", "/vocab/test"),
                    ("100", "music-occupation", "/vocab/test"),
                    ("f1", "music-occupation", "/vocab/music-occupation/1."),
                    ("f2", "music-occupation", "/vocab/music-occupation/1."),
                    ("f1", "sector", "/vocab/sector/2."),
                    ("f1", "sector", "/vocab/sector/3."),
                    ("f2", "sector", "/vocab/sector/3."),
                    ("f1", "historical", "Musicus"),
                ],
            )
            db.execute("insert into authority values('500','Example','1443')")
            db.executemany(
                "insert into items(entity_id,kind,seq) values(?,?,0)",
                [("500", "identifiers"), ("f1", "evidence"), ("f1", "relationships"), ("f2", "evidence")],
            )
        build(root)
        cls.catalogue = Catalogue(root)

    def setUp(self):
        supplement = {
            "catalogue_release": self.catalogue.release,
            "places": {
                "500": {
                    "label": "Silbermann Creek",
                    "identifiers": [
                        {"value": "1443", "catalogue_match": False},
                        {"value": "1444", "catalogue_match": False},
                    ],
                    "role_groups": [
                        {"source_code": "1.", "labels": {"en": "Birth"},
                         "members": [{"id": "f1"}]},
                        {"source_code": "3.", "labels": {"en": "Activity"},
                         "members": [{"id": "f2"}, {"id": "001"}]},
                    ],
                }
            },
        }
        self.enterContext(patch.object(places, "snapshot", return_value=supplement))
        self.enterContext(
            patch.object(
                places,
                "extra_index",
                return_value={
                    "001": {"id": "001", "label": "Silbermann associate"},
                },
            )
        )

    def results(self, query, cursor=0, limit=100, grouped=False):
        rows, more = places.search(
            self.catalogue, query, cursor, limit, grouped=grouped
        )
        return [r["id"] for r in rows], more

    def test_text_search_groups_before_paging_and_keeps_all_records(self):
        matches = [
            "f1",
            "f2",
            "a2",
            "a1",
            "500",
            "300",
            "200",
            "100",
            "101",
            "400",
            "001",
        ]
        query = {"q": "Silbermann"}
        self.assertEqual(self.results(query), (matches, False))
        for start in range(len(matches) + 1):
            with self.subTest(start=start):
                self.assertEqual(
                    self.results(query, start, 3),
                    (matches[start : start + 3], start + 3 < len(matches)),
                )
        self.assertEqual(
            self.results({**query, "release": "search-test"})[0], matches[:-1]
        )
        self.assertEqual(
            self.results({**query, "field": "historical", "exact": "1"})[0], ["a1"]
        )
        self.assertEqual(
            self.results({**query, "field": "name", "type": "Person"})[0],
            ["f1", "f2", "a2"],
        )
        self.assertEqual(self.results({"concept": "/vocab/test"})[0], ["f1", "100"])
        self.assertEqual(self.results({"q": "1443", "field": "identifier"})[0], ["500"])
        self.assertEqual(self.results({"q": "1444", "field": "identifier"})[0], ["500"])

    def test_person_first_browse_and_original_api_cursor(self):
        grouped, _ = places.search(self.catalogue, {}, 0, 100, grouped=True)
        classes = [row["type"] for row in grouped]
        self.assertEqual(classes, sorted(classes, key=FAMILIES.index))
        self.assertEqual([row["id"] for row in grouped[:4]], ["a2", "f1", "f2", "a1"])
        self.assertEqual(self.results({"type": "Person", "sort": "id"})[0], ["a1", "a2", "f1", "f2"])
        self.assertEqual(self.results({"type": "Person", "status": "reference_only"})[0], ["a1"])
        self.assertEqual(self.results({"q": "a1", "field": "identifier"})[0], ["a1"])
        for cursor in range(len(grouped)):
            page, more = places.search(self.catalogue, {}, cursor, 3, grouped=True)
            self.assertEqual(page, grouped[cursor : cursor + 3])
            self.assertEqual(more, cursor + 3 < len(grouped))
        self.assertEqual(self.results({}, 0, 1)[0], ["100"])
        self.assertEqual(self.results({}, 10, 1), (["001"], False))
        self.assertEqual(self.results({"release": "search-test"}, 10, 1), ([], False))

    def test_live_suggestions_respect_fields_and_show_native_ids(self):
        def suggestions(term, **params):
            return [
                r["id"]
                for r in places.suggestions(self.catalogue, {"q": term, **params})
            ]

        self.assertEqual(suggestions("S"), [])
        self.assertEqual(suggestions("Si")[:3], ["f1", "f2", "a2"])
        self.assertEqual(suggestions("Si", type="Person"), ["f1", "f2", "a2"])
        self.assertEqual(suggestions("Si", type="Resource"), ["100", "101"])
        self.assertEqual(suggestions("Silbermann", field="historical", exact="1"), ["a1"])
        self.assertEqual(suggestions("Si", concept="/vocab/test"), ["f1", "100"])
        self.assertEqual(suggestions("1444"), ["500"])
        self.assertEqual(suggestions("001"), ["001"])
        self.assertEqual(suggestions("001", release="search-test"), [])

    def test_composable_facet_counts_and_all_selected_concepts(self):
        query = {
            "type": "Person",
            "concepts": "/vocab/sector/3.,/vocab/sector/2.,/vocab/music-occupation/1.",
        }
        rows, more, metrics = places.search(self.catalogue, query, 1, 1, metrics=True)
        self.assertEqual(([row["id"] for row in rows], more, metrics["total"]), (["f2"], False, 2))
        self.assertEqual(metrics["wording"], [{"literal": "Musicus", "count": 1}])
        rows, more, metrics = places.search(self.catalogue, {**query, "match": "all"}, 0, 1, metrics=True)
        self.assertEqual(([row["id"] for row in rows], more, metrics["total"]), (["f1"], False, 1))
        self.assertEqual(self.results({**query, "wording": "Musicus"}), (["f1"], False))
        self.assertEqual(self.results({**query, "wording": "musicus"}), ([], False))
        self.assertEqual(search_filters({**query, "cursor": "80", "limit": "1", "match": "all"}), {
            "type": "Person",
            "concepts": "/vocab/music-occupation/1.,/vocab/sector/2.,/vocab/sector/3.",
            "match": "all",
        })

    def test_facet_totals_include_appended_reference_and_scope_sampling(self):
        _, _, combined = places.search(self.catalogue, {}, 0, 1, metrics=True, sampling_ids=("100",))
        self.assertEqual(combined["total"], 11)
        self.assertEqual(combined["types"]["Entity"], 2)
        self.assertEqual(combined["sampling"], 1)
        rows, _, selected = places.search(self.catalogue, {"sampling": "1"}, 0, 1, metrics=True, sampling_ids=("100",))
        self.assertEqual([item["id"] for item in rows], ["100"])
        self.assertEqual(selected["total"], 1)

    def test_advanced_facets_compose_and_keep_the_place_snapshot_scope(self):
        query = {"type": "Person", "place": "500", "has_evidence": "1", "has_relationships": "1"}
        rows, more, metrics = places.search(self.catalogue, query, 0, 1, metrics=True)
        self.assertEqual(([row["id"] for row in rows], more, metrics["total"]), (["f1"], False, 1))
        self.assertEqual(search_filters(query)["has"], "evidence,relationships")
        self.assertEqual(self.results({**query, "place_role": "3."}), ([], False))
        self.assertEqual(self.results({"place": "500", "place_role": "3."})[0], ["f2", "001"])
        self.assertEqual(self.results({"place": "500", "status": "snapshot_reference"})[0], ["001"])
        self.assertEqual(self.results({"identifier_scheme": "Example", "has_identifiers": "1"})[0], ["500"])
        self.assertEqual(self.results({"identifier_scheme": "example"})[0], [])

    def test_exact_source_id_and_retained_reference_status(self):
        self.assertEqual(self.results({"q": "a1", "status": "master"})[0], [])
        self.assertEqual(self.results({"q": "a1", "status": "reference_only"})[0], ["a1"])
        with self.assertRaises(ValueError):
            search_filters({"place_role": "3."})
        with self.assertRaises(ValueError):
            search_filters({"has": "not-a-public-section"})

    @unittest.skipUnless(
        os.environ.get("MXP_CATALOGUE_SQLITE"), "requires the released catalogue"
    )
    def test_silbermann_in_the_preserved_catalogue(self):
        cat = Catalogue(Path(os.environ["MXP_CATALOGUE_SQLITE"]).parent)
        rows, more = cat.search({"q": "Silbermann"}, 0, 100)
        self.assertFalse(more)
        self.assertEqual([row["id"] for row in rows[:3]], ["s4066", "s4164", "s4221"])
        self.assertEqual([row["type"] for row in rows[:3]], ["Person"] * 3)
        self.assertIn(("5040117", "Resource"), [(r["id"], r["type"]) for r in rows])

    @unittest.skipUnless(
        os.environ.get("MXP_CATALOGUE_SQLITE"), "requires the released catalogue"
    )
    def test_original_id_case_collision_in_the_preserved_catalogue(self):
        cat = Catalogue(Path(os.environ["MXP_CATALOGUE_SQLITE"]).parent)
        for ident, status in (("B2817", "reference_only"), ("b2817", "master")):
            with self.subTest(ident=ident):
                rows, _ = cat.search({"q": ident, "field": "identifier"}, 0, 2)
                self.assertEqual((rows[0]["id"], rows[0]["record_status"]), (ident, status))
