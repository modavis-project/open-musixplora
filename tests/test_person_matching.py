"""Exercise exact person matches against public assertion rows."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from build_release import INDEXES, SCHEMA, pack
from catalogue import Catalogue
from discovery import build
from person_matching import lookup


class PersonMatchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        path = Path(directory.name)
        release = "mxp-" + "a" * 16
        cls.edition = SimpleNamespace(base=release, selector="1", id="ed-" + "b" * 20, number=1)
        label = "Johann Daniel Silbermann"
        with closing(sqlite3.connect(path / "catalogue.sqlite")) as db, db:
            db.executescript(SCHEMA + INDEXES)
            db.execute("insert into meta values('release',?)", (release,))
            for identifier, kind, display in (
                ("s4223", "Person", label), ("s4224", "Person", label),
                ("k1159", "Person", "Stephan Cuntz"), ("m0001", "Person", "Émile Schmitt"),
                ("o0001", "Organization", label), ("c0001", "Person", "Known name"),
            ):
                db.execute("insert into entities values(?,?,?,'master',?)",
                           (identifier, kind, display, pack({})))

            def add(identifier, kind, rows):
                for i, item in enumerate(rows):
                    item["evidence"] = [f"/api/v1/evidence/aa-{i}"]
                    db.execute("insert into items values(?,?,?,?)", (identifier, kind, i, pack(item)))
                    if item.get("category") == "name":
                        db.execute("insert into entity_names values(?,?)", (identifier, item["value"]))
                    if kind == "identifiers":
                        db.execute("insert into authority values(?,?,?)", (identifier, item["scheme"], item["value"]))

            def date(earliest, latest, wording):
                return {"category": "date", "type": "birth", "source_value": wording,
                        "earliest": earliest, "latest": latest,
                        "precision": "day" if earliest == latest else "year"}

            for identifier, recorded in (
                ("s4223", date("1717-05-31", "1717-05-31", "1717 Mai 31")),
                ("s4224", date("1745-01-01", "1745-12-31", "1745")),
            ):
                add(identifier, "statements", [
                    {"category": "name", "component": "given_name", "value": "Johann Daniel"},
                    {"category": "name", "component": "family_name", "value": "Silbermann"},
                    recorded,
                ])
            add("s4223", "identifiers", [{"scheme": "GND", "value": "138453039"}, {"scheme": "DOPD", "value": "E010791"}])
            add("s4224", "identifiers", [{"scheme": "MUSA", "value": "100057323"}])
            add("k1159", "statements", [{"category": "name", "component": "family_name", "value": "Kuntsch"}])
            add("k1159", "identifiers", [{"scheme": "MIMO", "value": "0000604"}])
            add("o0001", "identifiers", [{"scheme": "GND", "value": "138453039"}])
            add("c0001", "identifiers", [{"scheme": "GND", "value": "138453039"}])
        build(path)
        cls.catalogue = Catalogue(path)

    def request(self, **params):
        return lookup(self.catalogue, self.edition, params)

    def test_authority_scheme_and_value_must_match_one_person_assertion(self):
        reply = self.request(scheme="GND", value="138453039")
        self.assertEqual([row["id"] for row in reply["items"]], ["c0001", "s4223"])
        reason = reply["items"][1]["matches"][0]
        self.assertEqual((reason["scheme"], reason["value"]), ("GND", "138453039"))
        self.assertEqual(reason["assertions"][0]["evidence"], ["/version/1/api/v1/evidence/aa-0"])
        for scheme, value in [("gnd", "138453039"), ("DOPD", "138453039"), ("DOPD", "e010791"), ("MIMO", "604")]:
            with self.subTest(scheme=scheme, value=value):
                self.assertEqual(self.request(scheme=scheme, value=value)["total"], 0)
        self.assertEqual(self.request(scheme="MIMO", value="0000604")["items"][0]["id"], "k1159")
        generic, _ = self.catalogue.search(
            {"q": "138453039", "field": "identifier", "type": "Person", "identifier_scheme": "DOPD"}, 0, 10,
        )
        self.assertEqual([row["id"] for row in generic], ["s4223"])

    def test_names_are_normalized_whole_forms_with_pagination_and_evidence(self):
        name = " JOHANN  Daniel  Silbermann "
        first = self.request(name=name, limit=1)
        self.assertEqual(first["total"], 2)
        self.assertEqual(first["items"][0]["id"], "s4223")
        self.assertTrue(first["next"].startswith("/version/1/api/v1/person-matches?"))
        second = self.request(name=name, limit=1, cursor=1)
        self.assertEqual(second["items"][0]["id"], "s4224")
        self.assertIsNone(second["next"])
        kind = second["items"][0]["matches"][0]
        self.assertEqual(kind["kind"], "catalogue_label")
        self.assertEqual([row["value"] for row in kind["assertions"]], ["Johann Daniel", "Silbermann"])
        alias = self.request(name="kuntsch")["items"][0]
        self.assertEqual((alias["id"], alias["matches"][0]["kind"]), ("k1159", "recorded_name"))
        self.assertEqual(self.request(name="Johann Daniel Silberman")["total"], 0)
        self.assertEqual(self.request(name="e\u0301mile schmitt")["items"][0]["id"], "m0001")
        self.assertEqual(self.request(name="Emile Schmitt")["total"], 0)

    def test_seed_preserves_conflicting_dates_and_original_identity(self):
        first, second = self.request(id="s4223")["items"]
        self.assertEqual(first["id"], "c0001")  # shared identifier before name match
        self.assertEqual(first["matches"][0]["anchor_assertions"][0]["value"], "138453039")
        self.assertEqual(first["date_conflicts"], [])  # missing date stays unknown
        self.assertEqual(second["id"], "s4224")
        self.assertEqual(second["date_conflicts"], ["birth"])
        self.assertEqual(second["dates"][0]["precision"], "year")
        self.assertEqual(second["links"]["compare"], "/version/1/en/person-evidence?a=s4223&b=s4224")
        for criteria in ({}, {"scheme": "GND"}, {"id": "s4223", "name": "Johann"}, {"name": " "}, {"limit": 101}):
            with self.subTest(criteria=criteria), self.assertRaises(ValueError):
                self.request(**criteria)
        with self.assertRaises(KeyError):
            self.request(id="o0001")

    def test_numbered_http_route(self):
        from editions import Registry
        from ops.publication import bootstrap
        from test_editions import bundle, running

        with TemporaryDirectory() as scratch:
            archive = Path(scratch)
            directory = bundle(archive, 1)
            catalogue = Catalogue(directory)
            bootstrap(archive, directory.name)
            with running(catalogue, Registry(catalogue, archive)) as get:
                status, headers, raw = get("/version/1/api/v1/person-matches?name=Example+spelling+1")
                self.assertEqual(status, 200)
                self.assertEqual(headers["X-Catalogue-Edition"], directory.name)
                reply = json.loads(raw)
                self.assertEqual(reply["items"][0]["links"]["api"], "/version/1/api/v1/entities/A%20b")
                route = "/version/1/api/v1/person-matches"
                for release in ("1", directory.name, catalogue.release):
                    self.assertEqual(get(f"{route}?name=Example+spelling+1&release={release}")[0], 200)
                self.assertEqual(get(route + "?scheme=GND")[0], 400)
                self.assertEqual(get(route + "?id=unknown")[0], 404)
