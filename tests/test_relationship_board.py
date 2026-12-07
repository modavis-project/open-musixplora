import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from relationship_graph import board
from vocabulary import enrich


class RelationshipBoardTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup((folder := TemporaryDirectory()).cleanup)
        path = Path(folder.name) / "catalogue.sqlite"
        self.catalogue = SimpleNamespace(db=path)
        self.addCleanup((db := sqlite3.connect(path)).close)
        self.db = db
        db.executescript("""
            create table entities(id text primary key, label text, type text, status text);
            create table items(entity_id text, kind text, seq integer, body blob,
                               primary key(entity_id, kind, seq)) without rowid;
            insert into entities values
                ('3020016','Philharmonisches Orchester Würzburg','Organization','master'),
                ('a,b','Ada, Barbara','Person','master'),
                ('a b ','Mustertext','Resource','master');
        """)

    def add_projection(self, seq, kind, subject, obj, **fields):
        row = {"type": kind, "subject": {"id": subject}, "object": {"id": obj}, **fields}
        self.db.execute("insert into items values ('3020016','relationships', ?, ?)",
                        (seq, zlib.compress(json.dumps(row).encode())))
        self.db.commit()

    def test_scoped_projections_preserve_roles_and_unique_neighbor_cards(self):
        self.add_projection(0, "relationship", "3020016", "a,b", role="Beschäftigte",
                            controlled_term={"scheme": "musixplora:relationship-type", "code": "15"},
                            evidence=["/api/v1/evidence/example-a"], raw="omit this")
        self.add_projection(4, "relationship", "3020016", "a,b",
                            evidence=["/api/v1/evidence/example-b"])
        self.add_projection(5, "catalogue_link", "a b ", "3020016", direction="outgoing")
        self.add_projection(6, "source_redirect", "3020016", "a b ")
        self.add_projection(7, "relationship", "missing", "3020016")
        self.add_projection(9, "relationship", "3020016", "3020016")
        payload = enrich(board(self.catalogue, "3020016"))
        self.assertTrue(payload["complete"])
        self.assertEqual(payload["focus"]["label"], "Philharmonisches Orchester Würzburg")
        person, resource = payload["records"]
        self.assertEqual(person["label"], "Ada, Barbara")
        first, second = person["assertions"]
        self.assertEqual(first["role_term"]["id"], "/vocab/relationship-role/15~1")
        self.assertEqual(first["source_role"], "Beschäftigte")
        self.assertEqual(first["evidence"], ["/api/v1/evidence/example-a"])
        self.assertNotIn("raw", first)
        self.assertEqual(second["evidence"], ["/api/v1/evidence/example-b"])
        self.assertEqual(resource["id"], "a b ")
        self.assertEqual(resource["assertions"][0]["direction"], "incoming")
        conditions = {"direction": "reverse", "family": "Resource"}
        self.assertEqual(board(self.catalogue, "3020016", **conditions)["records"], [resource])
        self.assertEqual(board(self.catalogue, "3020016", mode="typed", **conditions)["records"], [])

    def test_cursor_tracks_the_next_unreturned_projection(self):
        self.add_projection(0, "relationship", "3020016", "a,b")
        self.add_projection(4, "catalogue_link", "a b ", "3020016")
        self.add_projection(8, "relationship", "3020016", "a,b")
        first = board(self.catalogue, "3020016", limit=1)
        self.assertEqual([item["id"] for item in first["records"]], ["a,b"])
        self.assertEqual(first["next_cursor"], 4)
        second = board(self.catalogue, "3020016", cursor=first["next_cursor"])
        self.assertEqual([item["id"] for item in second["records"]], ["a b ", "a,b"])
        self.assertIsNone(second["next_cursor"])
        self.assertFalse(second["complete"])
        with patch("relationship_graph.BOARD_SCAN_LIMIT", 1):
            filtered = board(self.catalogue, "3020016", direction="reverse")
        self.assertEqual(filtered["records"], [])
        self.assertEqual(filtered["next_cursor"], 4)

    def test_rejects_bad_query_parameters(self):
        for kwargs in ({"limit": 501}, {"cursor": -1}, {"family": "Wrong"}, {"mode": "all"},
                       {"direction": "outgoing"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                board(self.catalogue, "3020016", **kwargs)
        with self.assertRaises(KeyError):
            board(self.catalogue, "a b")
