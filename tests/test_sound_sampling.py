import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zlib

from sound_sampling import COVERAGE_FILE, export_static, from_catalogue, from_portable, load_coverage, summarize_coverage


EDITION = "ed-0123456789abcdef0123"
ORGAN = "4013925"
PIANO = "4013469"


def relation(subject, obj, token, subject_type="Sound", object_type="Object"):
    return {
        "subject": {"id": subject, "type": subject_type},
        "object": {"id": obj, "type": object_type},
        "evidence": ["/api/v1/evidence/" + token],
    }


def sound(identifier, midi, stop):
    return {"id": identifier, "type": "Sound", "facts": [
        {"type": "sound", "midi_note_number": str(midi), "midi_velocity": "127",
         "evidence": ["/api/v1/evidence/sound-1"]},
        {"type": "sound_modulator", "value": stop, "position": "0",
         "evidence": ["/api/v1/evidence/mod-2"]},
        {"type": "recording", "fundamental_frequency_hz": "105.34873352898",
         "evidence": ["/api/v1/evidence/recording-3"]},
        {"type": "recording_quality_note", "value": "xERR-03", "evidence": ["/api/v1/evidence/quality-4"]},
    ]}


class Reader:
    def __init__(self, rows, relationships):
        self.rows = rows
        block = {"first": rows[0]["id"], "last": rows[-1]["id"]}
        self.index = {"edition": {"id": EDITION}, "blocks": {"records": [block]}}
        self.ends = {"records": [block["last"]]}
        self.relationships = relationships
        self.reads = 0

    def get(self, key):
        assert key == ORGAN
        return {"relationships": self.relationships}

    def member(self, _):
        self.reads += 1
        return b"\n".join(json.dumps({"profile": profile}).encode() for profile in self.rows)


class SamplingTest(unittest.TestCase):
    def test_sqlite_portable_parity_and_static_checksum(self):
        profiles = [
            sound("7001", 36, "Fagott 8'"),
            sound("7002", 36, "Fagott 8'"),
            sound("7003", "invalid note", "Harfe"),
        ]
        rel = [
            relation("7001", ORGAN, "link-1"),
            relation("7001", ORGAN, "link-2"),
            relation(ORGAN, "7002", "link-3", "Object", "Sound"),
            relation("7003", ORGAN, "link-4"),
            relation("7004", ORGAN, "link-5"),
            relation("ignored", ORGAN, "link-6", "Resource"),
        ]
        reader = Reader(profiles, rel)
        packed = from_portable(reader, ORGAN)
        self.assertEqual(reader.reads, 1)
        self.assertEqual(packed["linked_records"], 4)
        self.assertEqual(packed["midi_notes"], [36])
        self.assertEqual(packed["unplotted"], [
            {"id": "7003", "has_record": True}, {"id": "7004", "has_record": False},
        ])
        samples = packed["configurations"][0]["samples"]
        self.assertEqual([row["id"] for row in samples], ["7001", "7002"])
        self.assertEqual(samples[0]["evidence"]["instrument_link"], ["link-1", "link-2"])
        self.assertEqual(samples[0]["recordings"][0]["fundamental_frequency_hz"], "105.34873352898")
        self.assertEqual(samples[0]["quality_notes"][0]["evidence"], ["quality-4"])

        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            db_path = dest / "catalogue.sqlite"

            class Catalogue:
                db = db_path

            def compress(item):
                return zlib.compress(json.dumps(item).encode())

            with sqlite3.connect(db_path) as db:
                db.execute("CREATE TABLE entities (id TEXT PRIMARY KEY, type TEXT, label TEXT, profile BLOB)")
                db.execute("CREATE TABLE items (entity_id TEXT, kind TEXT, seq INTEGER, body BLOB)")
                db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
                db.execute("INSERT INTO meta VALUES ('release', 'catalogue-test')")
                db.executemany("INSERT INTO entities VALUES (?,?,?,?)",
                               [(profile["id"], "Sound", "Sound", compress(profile)) for profile in profiles]
                               + [(ORGAN, "Object", "Organ", b""), (PIANO, "Object", "Piano", b""),
                                  ("other-object", "Object", "Other object", b"")])
                db.executemany("INSERT INTO items VALUES (?, 'relationships', ?, ?)",
                               [(ORGAN, i, compress(row)) for i, row in enumerate(rel)])
                db.execute("INSERT INTO items VALUES (?, 'relationships', 0, ?)",
                           (PIANO, compress(relation("7002", PIANO, "link-piano"))))
                db.execute("INSERT INTO items VALUES ('other-object', 'relationships', 0, ?)",
                           (compress(relation("7003", "other-object", "unplottable")),))
            self.assertEqual(from_catalogue(Catalogue(), ORGAN, EDITION), packed)
            self.assertEqual(from_catalogue(Catalogue(), PIANO, EDITION)["linked_records"], 1)
            with self.assertRaises(KeyError):
                from_catalogue(Catalogue(), "other-object", EDITION)
            index = dest / EDITION
            index.mkdir()
            (index / COVERAGE_FILE).write_text(json.dumps(summarize_coverage(db_path, EDITION)))
            coverage = load_coverage(dest, EDITION, "catalogue-test")
            self.assertEqual(list(coverage), [PIANO, ORGAN])
            self.assertEqual(coverage[ORGAN]["plotted_records"], 2)
            self.assertEqual(coverage[PIANO]["midi_notes"], 1)
            with self.assertRaises(ValueError):
                load_coverage(dest, EDITION, "different-catalogue")
            descriptor = export_static(dest, reader)[ORGAN]
            content = (dest / descriptor["href"]).read_bytes()
            self.assertEqual(descriptor["bytes"], len(content))
            self.assertEqual(descriptor["sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual(json.loads(gzip.decompress(content)), packed)


if __name__ == "__main__":
    unittest.main()
