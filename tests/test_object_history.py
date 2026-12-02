"""Regression checks for event source claims and the scoped coordinate map."""

import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
import zlib

import object_history
from place_visualization import place_map


def endpoint(identifier, family):
    return {"id": identifier, "type": family, "label": identifier, "url": "/id/" + identifier}


def relation(a, b, kind="catalogue_link", code=None):
    result = {"subject": a, "object": b, "type": kind, "evidence": ["/api/v1/evidence/face-1"]}
    if code is not None:
        result["controlled_term"] = {"scheme": "musixplora:contribution-role", "code": code}
    return result


def packed(value):
    return zlib.compress(json.dumps(value).encode())


class ObjectHistory(unittest.TestCase):
    def test_event_context_and_coordinate_evidence(self):
        obj = endpoint("o0", "Object")
        event = endpoint("e0", "Event")
        place = endpoint("p0", "Place")
        generic = endpoint("p1", "Place")
        manufacture = {"type": "event_statement", "place_label": "source wording",
                       "dates": [{"type": "start_in_source", "source_value": "1965"},
                                 {"type": "end_in_source", "source_value": "1966"}]}
        located = {**manufacture, "place_label": "p0"}
        coordinate = {"type": "coordinates", "latitude": 50.5, "longitude": 12.2,
                      "evidence": ["/api/v1/evidence/face-2"]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalogue.sqlite"
            with sqlite3.connect(path) as db:
                db.executescript("create table entities (id text, type text, label text, status text, profile blob);"
                                 "create table items(entity_id text, kind text, seq int, body blob);")
                db.executemany("insert into entities values (?, ?, ?, 'master', ?)", [
                    (item["id"], item["type"], item["label"], packed({**item, "facts": facts})) for item, facts in (
                        (obj, []), (event, [manufacture, located]), (place, [coordinate]), (generic, [coordinate]),
                    )
                ])
                db.executemany("insert into items values (?, 'relationships', ?, ?)", [
                    ("o0", 0, packed(relation(event, obj))),
                    ("e0", 0, packed(relation(event, place, "contribution", "21.03."))),
                    ("e0", 1, packed(relation(event, generic))),
                ])
            cat = SimpleNamespace(db=path)
            self.assertTrue(object_history.has_events(cat, "o0"))
            result = object_history.payload(cat, "o0")
            self.assertEqual(result["total"], 1)
            self.assertIsNone(result["next"])
            self.assertEqual(result["events"][0]["facts"][0], manufacture)
            self.assertEqual(result["events"][0]["facts"][1]["place"]["binding"], "catalogue_relationship")
            self.assertEqual(result["events"][0]["facts"][1]["place"]["id"], "p0")
            self.assertEqual(result["events"][0]["facts"][1]["place"]["evidence"], ["/api/v1/evidence/face-1"])
            points = result["events"][0]["places"]
            self.assertEqual([point["id"] for point in points], ["p0"])
            self.assertEqual(points[0]["evidence"], ["/api/v1/evidence/face-1", "/api/v1/evidence/face-2"])
            self.assertFalse(object_history.has_events(cat, "e0"))

    def test_map_coverage_excludes_different_place_ids(self):
        snapshot = {"places": {
            "p0": {"label": "Shown", "coordinates": [{"source_id": "p0", "latitude": 50, "longitude": 20}]},
            "p1": {"label": "Different ID", "coordinates": [{"source_id": "p0", "latitude": 50, "longitude": 20}]},
            "p2": {"label": "Missing", "coordinates": [{}]},
        }}
        markup = place_map(snapshot, "en", lambda identifier: "/places/" + identifier)
        self.assertIn("1 of 3 places have recorded coordinates", markup)
        self.assertIn("/places/p0", markup)
        self.assertNotIn("/places/p1", markup)
        self.assertNotIn("/places/p2", markup)
