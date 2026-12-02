from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from build_portable_records import json_bytes, write_blocks
from build_static_site import detach
from portable_place_links import write_portable_place_links
from portable_records import FORMAT, PortableRecords


def entity(identifier, kind, label, status="master", **fields):
    return {"profile": {"id": identifier, "type": kind, "label": label, "record_status": status, **fields}}


def attested(place, label, role):
    return {"place_id": place, "place_label": label, "role": {"source_code": role},
            "place_url": "/version/1/api/v1/place-snapshot/places/" + place}


class PortablePlaceLinksTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.version = Path(tmp.name) / "1"
        self.version.mkdir()
        def role(label, code):
            return {"role": "local role", "label": label, "controlled_term": {"code": code}}
        places = [role("MONS", "1."), role("Mons", "2."), role("  Empoli ", "1."),
                  role("Mons", "3."), role("Unknown", "1."), role("Only reference", "1.")]
        person = entity("B ", "Person", "Person", places=places)
        person["statements"] = [{"category": "place", **r} for r in places]
        person["place_snapshot"] = {"attestations": [attested("p1", "Mons", "1."),
                                                     attested("p1", "Mons", "3."),
                                                     attested("p2", "Mons", "3.")]}
        event = entity("b", "Event", "Event", facts=[{"type": "event_statement", "place_label": "Mons"}])
        event["relationships"] = [{
            "subject": {"id": "p2", "type": "Place", "url": "/version/1/id/p2", "label": "Mons"},
            "object": {"id": "b"}, "type": "contribution", "evidence": ["/api/v1/evidence/s1"],
            "controlled_term": {"scheme": "musixplora:contribution-role", "code": "21.03."},
        }]
        self.entities = [person, event, entity("p1", "Place", "Mons"), entity("p2", "Place", "Mons"),
                         entity("p3", "Place", "Empoli"), entity("p4", "Place", "Only reference", "snapshot_reference")]
        with ZipFile(self.version / "records.zip", "w") as archive:
            records = [(r["profile"]["id"], json_bytes(r)) for r in self.entities]
            blocks = {"records": write_blocks(archive, "records", records, target_size=100),
                      "evidence": write_blocks(archive, "evidence", [("e", json_bytes({"evidence_id": "e"}))])}
        archived = (self.version / "records.zip").read_bytes()
        index = {"format": FORMAT, "edition": {"number": 1},
                 "archive": {"name": "records.zip", "bytes": len(archived), "sha256": sha256(archived).hexdigest()},
                 "counts": {"records": len(self.entities), "evidence": 1}, "metadata": {}, "blocks": blocks}
        (self.version / "index.json").write_bytes(json_bytes(index))
        self.pin = sha256((self.version / "index.json").read_bytes()).hexdigest()
        with PortableRecords(self.version / "index.json") as reader:
            detach(reader, self.version / "blocks")

    def test_exact_archive_ids_role_evidence_and_unambiguous_names(self):
        result = write_portable_place_links(self.version, self.pin)
        self.assertEqual(result, write_portable_place_links(self.version, self.pin))
        self.assertEqual(result["counts"]["by_binding"], {"source_attested": 1, "exact_name": 1,
                                                        "catalogue_relationship": 1})
        self.assertEqual(result["counts"]["master_places"], 3)
        self.assertEqual(result["counts"]["linked_records"], 2)
        def read(identifier):
            shard = result["shards"][sha256(identifier.encode()).hexdigest()[:2]]
            content = (self.version / shard["path"]).read_bytes()
            self.assertEqual(sha256(content).hexdigest(), shard["sha256"])
            self.assertEqual(len(content), shard["bytes"])
            return json.loads(content)[identifier]
        linked = read("B ")
        self.assertEqual([r[:3] for r in linked], [["place", "1.", "MONS"], ["place", "1.", "  Empoli "]])
        self.assertEqual(linked[0][3]["id"], "p1")
        self.assertEqual(linked[0][3]["evidence"], ["/version/1/api/v1/place-snapshot/places/p1"])
        self.assertNotIn("evidence", linked[1][3])
        self.assertEqual(linked[1][3]["url"], "https://musixplora.modavis.org/version/1/id/p3")
        edge, = read("b")
        self.assertEqual(edge[:3], ["event", "", "Mons"])
        self.assertEqual(edge[3]["id"], "p2")
        self.assertEqual(edge[3]["evidence"], ["/version/1/api/v1/evidence/s1"])
        self.assertEqual(sha256((self.version / "index.json").read_bytes()).hexdigest(), self.pin)
        with PortableRecords(self.version / "index.json") as reader:
            self.assertEqual(reader.get("B "), self.entities[0])

    def test_corrupt_inputs_do_not_install_shards(self):
        with self.assertRaises(ValueError):
            write_portable_place_links(self.version, "0" * 64)
        block = next((self.version / "blocks/records").glob("*.deflate"))
        block.write_bytes(block.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            write_portable_place_links(self.version, self.pin)
        self.assertFalse((self.version / "place-links").exists())
