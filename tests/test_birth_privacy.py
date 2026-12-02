from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from build_release import SCHEMA, INDEXES, pack
from catalogue import decoded
from ops.prepare_birth_privacy import (
    PUBLIC_COUNT,
    database,
    mask_concordance,
    mask_places,
    mask_person,
    omitted_evidence,
)


class BirthPrivacyTests(unittest.TestCase):
    def setUp(self):
        row = "/api/v1/evidence/source-0"
        place = "/api/v1/evidence/place-1"
        public = "/api/v1/evidence/names-2"
        self.birth = {
            "category": "date", "type": "birth", "precision": "day",
            "source_value": "2000 01 02", "earliest": "2000-01-02",
            "latest": "2000-01-02", "evidence": [row],
        }
        self.birthplace = {
            "category": "place", "role": "Geburtsort", "label": "Birth city",
            "controlled_term": {"scheme": "musixplora:place-role", "code": "1."},
            "evidence": [place],
        }
        self.activity = {
            "category": "place", "role": "Place of activity", "label": "Work town",
            "controlled_term": {"scheme": "musixplora:place-role", "code": "3."},
            "evidence": [public],
        }
        self.name = {"category": "name", "value": "Sample Person", "evidence": [row, public]}
        self.profile = {
            "id": "p0001", "label": self.name["value"], "type": "Person",
            "names": [self.name], "dates": [self.birth], "places": [self.birthplace, self.activity],
        }
        self.sections = {
            "statements": [self.name, self.birth, self.birthplace, self.activity],
            "relationships": [{"type": "documented_professional_role", "evidence": [public]}],
            "identifiers": [{"scheme": "GND", "value": "synthetic", "evidence": [public]}],
            "evidence": [
                {"id": "source-0", "collection": "Person record", "href": row},
                {"id": "place-1", "collection": "Place statement", "href": place},
                {"id": "names-2", "collection": "Name dictionary", "href": public},
            ],
        }

    def test_only_selected_facts_and_their_raw_row_evidence_are_removed(self):
        hidden = omitted_evidence(self.sections)
        person, sections = mask_person(self.profile, self.sections, hidden, set())
        self.assertEqual(hidden, {"source-0", "place-1"})
        self.assertEqual(person["id"], self.profile["id"])
        self.assertEqual(person["dates"], [])
        self.assertEqual([row["label"] for row in person["places"]], ["Work town"])
        self.assertEqual(person["statements_count"], 2)
        self.assertEqual(sections["relationships"], self.sections["relationships"])
        self.assertEqual(sections["identifiers"], self.sections["identifiers"])
        self.assertEqual(sections["statements"][0]["evidence"], ["/api/v1/evidence/names-2"])
        self.assertEqual([row["id"] for row in sections["evidence"]], ["names-2"])

    def test_database_rebuild_preserves_unselected_bytes_and_removes_raw_row_fixity(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, dest = [Path(tmp) / n for n in ("input.sqlite", "catalogue.sqlite")]
            with closing(sqlite3.connect(source)) as db, db:
                db.executescript(SCHEMA + INDEXES)
                unselected = pack({"id": "p0002", "type": "Person", "dates": [self.birth]})
                db.executemany("insert into entities values(?, 'Person', ?, 'master', ?)", [
                    ("p0001", self.profile["label"], pack(self.profile)),
                    ("p0002", "Other Person", unselected),
                ])
                for kind, items in self.sections.items():
                    db.executemany(
                        "insert into items values('p0001',?,?,?)",
                        ((kind, seq, pack(item)) for seq, item in enumerate(items)),
                    )
                db.executemany(
                    "insert into evidence_records values(?, 'synthetic')",
                    ((e["id"],) for e in self.sections["evidence"]),
                )
                counts = {k: len(v) for k, v in self.sections.items()}
                db.executemany(
                    "insert into meta values(?,?)",
                    [
                        ("release", "mxp-old"), ("projection_hash", "frozen"),
                        ("vocabulary_hash", "vocab"), ("coverage", json.dumps({"public": counts})),
                        *[(key, str(value)) for key, value in counts.items()],
                    ],
                )
            _, report = database(source, dest, {"p0001"}, set())
            self.assertEqual(report["p0001"]["birth_date_statements"], 1)
            self.assertEqual(report["p0001"]["birthplace_statements"], 1)
            with closing(sqlite3.connect(dest)) as db:
                self.assertEqual(db.execute(
                    "select profile from entities where id='p0002'"
                ).fetchone()[0], unselected)
                self.assertEqual(
                    [0, 1],
                    [seq for (seq,) in db.execute(
                        "select seq from items where entity_id='p0001' and kind='statements' order by seq"
                    )],
                )
                self.assertEqual(
                    db.execute("select id from evidence_records").fetchall(), [("names-2",)]
                )
                self.assertEqual(db.execute(
                    "select value from meta where key=?", (PUBLIC_COUNT,)
                ).fetchone(), ("1",))
                self.assertEqual(decoded(db.execute(
                    "select profile from entities where id='p0001'"
                ).fetchone()[0])["dates"], [])

    def test_reverse_place_membership_and_legacy_json_direct_links_are_removed(self):
        person = {"id": "p0001", "catalogue_status": "master"}
        other = {"id": "p0002", "catalogue_status": "master"}
        snapshot = {"catalogue_release": "old", "counts": {}, "provenance": {}, "places": {
            "loc1": {
                "source_url": "https://example.org/raw",
                "payload_sha256": "synthetic",
                "role_groups": [
                    {"source_code": "1.", "members": [person, other]},
                    {"source_code": "3.", "members": [person]},
                ],
            },
        }}
        self.assertEqual(mask_places(snapshot, {"p0001"}, "mxp-new"), {"p0001": 1})
        place = snapshot["places"]["loc1"]
        self.assertEqual([g["members"] for g in place["role_groups"]], [[other], [person]])
        self.assertFalse({"source_url", "payload_sha256"} & place.keys())
        self.assertEqual(snapshot["counts"]["role_memberships"], 2)
        zenodo = {"scheme": "zenodo-json", "source": "legacy"}
        gnd = {"scheme": "GND", "source": "authority"}
        links = {
            "records": {"p0001": [zenodo, gnd], "p0002": [zenodo]},
            "counts": {}, "sources": {"legacy": {}, "authority": {}},
        }
        self.assertEqual(mask_concordance(links, {"p0001"}), {"p0001": 1})
        self.assertEqual(links["records"], {"p0001": [gnd], "p0002": [zenodo]})
