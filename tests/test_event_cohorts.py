from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import json
import sqlite3
import unittest
import zlib

import event_cohorts


EDITION = "ed-6745c36ef4229a18872a"
BASE = "mxp-test"
ACTOR = "3030172"
QUERY = {"action": "04.", "actor": ACTOR, "role": "04.", "year_from": "1930", "year_to": "1935"}


def packed(data):
    return zlib.compress(json.dumps(data).encode())


def term(code, form):
    return {"scheme": "musixplora:contribution-role", "code": code, "matched_as": [form]}


def claim(code, lower=None, upper=None, source=""):
    dates = [{"type": "start_in_source", "earliest": lower, "latest": upper, "source_value": source}] if lower else []
    return {"type": "event_statement", "controlled_term": term(code, "action"),
            "dates": dates, "evidence": ["/api/v1/evidence/example-claim-10"]}


def relation(event, actor, code, form="actor"):
    return {"type": "contribution", "subject": {"id": event, "label": event, "type": "Event", "url": "/record"},
            "object": {"id": actor, "label": actor, "type": "Organization", "url": "/record"},
            "controlled_term": term(code, form), "evidence": ["/api/v1/evidence/example-actor-20"]}


class EventCohorts(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.cat = SimpleNamespace(db=self.root / "catalogue.sqlite")
        self.edition = SimpleNamespace(id=EDITION, number=1, selector="1", base=BASE)
        con = sqlite3.connect(self.cat.db)
        try:
            con.executescript("""
                CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE entities(id TEXT PRIMARY KEY,type TEXT,status TEXT,label TEXT,profile BLOB);
                CREATE TABLE items(entity_id TEXT, kind TEXT, seq INTEGER, body BLOB);
                CREATE INDEX items_lookup ON items(entity_id,kind,seq);
            """)
            con.execute("INSERT INTO meta VALUES ('release', ?)", (BASE,))
            for event, fact, relationships in (
                ("1", claim("04.", "1931-01-01", "1931-12-31", "1931"), [relation("1", ACTOR, "04.")]),
                ("2", claim("04.", "1904-01-01", "1933-12-31", "nach 1904"), [relation("2", ACTOR, "04.")]),
                ("3", claim("04.", "1970-01-01", "1970-12-31"), [relation("3", ACTOR, "04.")]),
                ("4", claim("04."), [relation("4", ACTOR, "04.")]),
                ("5", claim("04.", "1931-01-01", "1931-01-01"), [
                    relation("5", ACTOR, "03.06.04."), relation("5", "Other organization", "04.")
                ]),
                ("6", claim("03.06.04.", "1932-01-01", "1932-12-31"), [relation("6", ACTOR, "04.")]),
                ("7", claim("04.", "1932-01-01", "1932-12-31"), [relation("7", ACTOR, "04.", "action")]),
            ):
                profile = {"id": event, "facts": [fact]}
                con.execute("INSERT INTO entities VALUES (?, 'Event', 'master', ?, ?)",
                            (event, f"Event {event}", packed(profile)))
                con.executemany("INSERT INTO items VALUES (?, 'relationships', ?, ?)",
                                ((event, i, packed(row)) for i, row in enumerate(relationships)))
            con.commit()
        finally:
            con.close()
        out = self.root / EDITION
        self.receipt = event_cohorts.build(self.cat.db, out, EDITION)
        self.index = event_cohorts._verified(self.root, EDITION)

    def test_event_date_and_participant_filters(self):
        scoped = event_cohorts.result(self.index, self.cat, self.edition, QUERY)
        self.assertEqual(scoped["coverage"], {"cohort": 4, "bounded": 3, "unbounded": 1,
                                              "within": 1, "overlap_only": 1, "outside": 1})
        self.assertEqual([item["id"] for item in scoped["items"]], ["1"])
        self.assertEqual(scoped["items"][0]["participants"][0]["evidence"],
                         ["/version/1/api/v1/evidence/example-actor-20"])
        combined = {**QUERY, "date_match": "overlap"}
        overlaps = event_cohorts.result(self.index, self.cat, self.edition, {**combined, "limit": "1", "cursor": "1"})
        self.assertEqual(overlaps["total"], 2)
        self.assertEqual(overlaps["items"][0]["statements"][0]["dates"][0]["source_value"], "nach 1904")
        self.assertEqual(overlaps["items"][0]["match"], "overlap_only")
        self.assertEqual(event_cohorts.export(self.index, self.cat, self.edition, combined)["items"][1:], overlaps["items"])
        with self.assertRaises(event_cohorts.ExportLimit) as cap:
            event_cohorts.export(self.index, self.cat, self.edition, combined, max_rows=1)
        self.assertEqual(cap.exception.limit, 1)

    def test_invalid_and_unbounded_filters(self):
        with self.assertRaises(ValueError):
            event_cohorts.normalize({"year_from": "2000", "year_to": "1900"})
        with self.assertRaises(ValueError):
            event_cohorts.normalize({"year_from": "1930", "date_match": "unbounded"})
        query = {"action": "04.", "actor": ACTOR, "role": "04.", "date_match": "unbounded"}
        report = event_cohorts.result(self.index, self.cat, self.edition, query)
        self.assertEqual([item["id"] for item in report["items"]], ["4"])
        self.assertEqual(sum(bin["within"] for bin in report["timeline"]), 2)

    def test_index_integrity(self):
        self.assertEqual(self.receipt["events"], 7)
        with self.index.open("rb+") as stream:
            stream.seek(100)
            stream.write(b"modified")
        event_cohorts._verified.cache_clear()
        with self.assertRaisesRegex(ValueError, "checksum"):
            event_cohorts._verified(self.root, EDITION)

    def test_object_title_obeys_the_same_event_and_export_filters(self):
        self.cat.search = lambda params, *_args, **_kwargs: (
            [{"id": "instrument"}] if params["q"] == "Viola d’amore" else [], False
        )
        target = {"id": "instrument", "type": "Object", "url": "/id/instrument"}
        with sqlite3.connect(self.cat.db) as con:
            for event in ("1", "3"):
                row = {"type": "catalogue_link", "subject": target,
                       "object": {"id": event, "type": "Event", "url": "/id/" + event}}
                con.execute("INSERT INTO items VALUES (?, 'relationships', ?, ?)", ("instrument", int(event), packed(row)))
        query = {**QUERY, "object_q": "Viola d’amore"}
        report = event_cohorts.result(self.index, self.cat, self.edition, query)
        self.assertEqual(report["coverage"]["cohort"], 2)
        self.assertEqual([item["id"] for item in report["items"]], ["1"])
        self.assertEqual(event_cohorts.export(self.index, self.cat, self.edition, query)["items"], report["items"])

    def test_map_uses_matching_statements_and_explains_place_resolution(self):
        self.cat.search = lambda *_args, **_kwargs: ([{"id": "instrument"}], False)
        instrument = {"id": "instrument", "type": "Object", "url": "/id/instrument"}
        with sqlite3.connect(self.cat.db) as con:
            for event in ("1", "2", "4", "5", "7"):
                row = {"type": "catalogue_link", "subject": instrument,
                       "object": {"id": event, "type": "Event", "url": "/id/" + event}}
                con.execute("INSERT INTO items VALUES (?, 'relationships', ?, ?)", ("instrument", int(event), packed(row)))
            for event, wording in (("1", "Straßburg"), ("5", "Neustadt"), ("7", "Weimar")):
                raw = con.execute("SELECT profile FROM entities WHERE id=?", (event,)).fetchone()[0]
                profile = json.loads(zlib.decompress(raw))
                profile["facts"][0]["place_label"] = wording
                if event == "1":
                    profile["facts"].append({**claim("04.", "1970-01-01", "1970-12-31"), "place_label": "London"})
                con.execute("UPDATE entities SET profile=? WHERE id=?", (packed(profile), event))
            for key, label, coordinates in (
                ("strasbourg", "Straßburg", (48.58, 7.75)), ("london", "London", (51.51, -0.13)),
                ("town-a", "Neustadt", (52.5, 9.5)), ("town-b", "Neustadt", (52.5, 13.0)), ("weimar", "Weimar", ()),
            ):
                facts = [{"type": "coordinates", "latitude": coordinates[0], "longitude": coordinates[1],
                          "evidence": ["/api/v1/evidence/coordinates-" + key]}] if coordinates else []
                con.execute("INSERT INTO entities VALUES (?, 'Place', 'master', ?, ?)",
                            (key, label, packed({"id": key, "label": label, "facts": facts})))
            site = relation("2", "unused", "21.03.", "site")
            site["object"] = {"id": "london", "type": "Place", "label": "London", "url": "/id/london"}
            site["evidence"] = ["/api/v1/evidence/place-link"]
            con.execute("INSERT INTO items VALUES ('2', 'relationships', 10, ?)", (packed(site),))
        index = self.root / "map-index"
        event_cohorts.build(self.cat.db, index, EDITION)
        index = index / event_cohorts.FILE
        query = {"object_q": "Viola d’amore", "action": "04.", "year_from": "1930", "year_to": "1935",
                 "date_match": "overlap", "limit": "1"}
        report = event_cohorts.result(index, self.cat, self.edition, query, geography=True)
        geography = report["geography"]
        self.assertEqual((geography["mapped_events"], geography["total_events"]), (2, 4))
        first, second, ambiguous, missing = geography["items"]
        self.assertEqual((first["original_place"], first["place"], first["binding"]), ("Straßburg", "strasbourg", "derived"))
        self.assertEqual((second["original_place"], second["place"], second["binding"]), ("", "london", "linked"))
        self.assertIn("/version/1/api/v1/evidence/place-link", second["evidence"])
        self.assertEqual(first["coordinate"]["evidence"], ["/version/1/api/v1/evidence/coordinates-strasbourg"])
        self.assertEqual((ambiguous["original_place"], ambiguous["binding"]), ("Neustadt", "unresolved"))
        self.assertNotIn("coordinate", missing)
        self.assertEqual(missing["place"], "weimar")
        self.assertEqual([item["id"] for item in report["items"]], ["1"])
        rendered = event_cohorts.page(index, self.cat, self.edition, "de", query, "/version/1/de/search/events")
        self.assertIn("2 von 4 Ereignissen auf der Karte", rendered)
        self.assertIn("Aus einem eindeutigen Ortsnamen abgeleitet", rendered)
        self.assertIn("Keine eindeutigen veröffentlichten Koordinaten", rendered)
        self.assertIn("/version/1/de/evidence/coordinates-strasbourg", rendered)
        self.assertIn("data-place-map=", rendered)
        unbounded = event_cohorts.result(index, self.cat, self.edition,
                                         {"object_q": query["object_q"], "date_match": "unbounded"}, geography=True)
        self.assertEqual(unbounded["geography"]["items"][0]["binding"], "unrecorded")
        self.assertNotIn("geography", event_cohorts.result(index, self.cat, self.edition, QUERY, geography=True))
        with patch.object(event_cohorts, "MAP_LIMIT", 1):
            limited = event_cohorts.result(index, self.cat, self.edition, query, geography=True)
        self.assertEqual(limited["geography"], {"limit": 1})
        self.assertEqual(limited["total"], 4)
