import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest
import zlib

from graph_topology import ARCHIVE, build


EDITION = "ed-" + "a" * 20
ROOT = Path(__file__).resolve().parents[1]


def fixture(path):
    entities = [
        ("A", "Person"), ("a", "Person"), ("peer", "Person"),
        ("event", "Event"), ("source", "Resource"), ("alias", "Entity"),
    ]
    edges = [
        ("A", "event", "contribution"), ("event", "a", "relationship"),
        ("A", "peer", "catalogue_link"), ("a", "peer", "relationship"),
        ("a", "A", "relationship"), ("A", "source", "catalogue_link"),
        ("source", "a", "catalogue_link"), ("alias", "a", "source_redirect"),
        ("alias", "A", "shared_media"), ("A", "no-record", "relationship"),
        ("A", "A", "relationship"),
    ]
    with sqlite3.connect(path) as db:
        db.execute("create table entities(id text primary key,type text)")
        db.executemany("insert into entities values(?,?)", entities)
        db.execute("create table items(kind text,body blob)")
        for source, target, kind in edges:
            row = {"subject": {"id": source}, "object": {"id": target}, "type": kind}
            compressed = zlib.compress(json.dumps(row).encode())
            for _ in range(2):  # Entries contain both viewpoints of each source assertion.
                db.execute("insert into items values('relationships', ?)", (compressed,))


class GraphTopologyTest(unittest.TestCase):
    def test_binary_generation_and_edition_binding(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            db = root / "catalogue.sqlite"
            fixture(db)
            (root / "edition.json").write_text(json.dumps({"id": EDITION}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "belongs to another edition"):
                build(db, root / ARCHIVE, "ed-" + "b" * 20)
            descriptor = build(db, root / ARCHIVE, EDITION)
            compressed = (root / ARCHIVE).read_bytes()
            self.assertEqual(descriptor["sha256"], sha256(compressed).hexdigest())
            self.assertTrue(gzip.decompress(compressed).startswith(b"MXPTOPO1" + EDITION.encode()))
            self.assertEqual(descriptor["pairs"], 9)
            self.assertEqual(descriptor["records"], 6)
            self.assertEqual(build(db, root / "second.gz", EDITION)["sha256"], descriptor["sha256"])

    @unittest.skipUnless(shutil.which("node"), "Node is required to verify the browser reader")
    def test_exact_paths_filters_and_paging(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            db = root / "catalogue.sqlite"
            fixture(db)
            descriptor = build(db, root / ARCHIVE, EDITION)
            subprocess.run(
                [
                    "node", "--input-type=module", "-e",
                    '''
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
import {decodeTopology} from "./web/graph-topology.mjs";

const descriptor = JSON.parse(process.argv[1]);
const raw = gunzipSync(readFileSync(process.argv[2]));
const index = decodeTopology(raw, descriptor);
assert.equal(index.family("A"), "Person");
assert.equal(index.family("event"), "Event");
assert.deepEqual(index.paths("A", "unknown").missing, ["unknown"]);
const typed = index.paths("A", "a");
assert.equal(typed.total, 2);
assert.deepEqual(typed.direct, [{from:"A",to:"a",forward:[],reverse:["relationship"]}]);
assert.deepEqual(typed.via.map(p => p.id), ["event"]);
assert.equal(index.paths("A", "a", {families:["Person"]}).total, 1);
assert.equal(index.paths("A", "a", {direction:"forward"}).total, 1);
assert.equal(index.paths("a", "A", {direction:"reverse"}).total, 1);

const broader = index.paths("A", "a", {mode:"catalogue", limit:1, offset:1});
assert.equal(broader.total, 4);
assert.equal(broader.viaTotal, 3);
assert.equal(broader.more, true);
assert.deepEqual(broader.via.map(p => p.id), ["peer"]);
assert.deepEqual(broader.via[0].steps[1].reverse, ["relationship"]);
assert.equal(index.paths("A", "a", {mode:"all"}).total, 5);
const page = index.neighbors("A", {mode:"catalogue", limit:2, offset:2});
assert.deepEqual(page.neighbors.map(n=>n.id), ["peer","source"]);
assert.equal(page.total, 4);
assert.equal(page.more, false);
assert.throws(() => decodeTopology(raw, {...descriptor, edition:"ed-" + "b".repeat(20)}));
assert.throws(() => decodeTopology(raw.subarray(0, -1), descriptor));
''',
                    json.dumps(descriptor), str(root / ARCHIVE),
                ],
                cwd=ROOT,
                check=True,
            )


if __name__ == "__main__":
    unittest.main()
