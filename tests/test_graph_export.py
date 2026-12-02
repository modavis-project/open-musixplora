import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from zipfile import ZipFile
import zlib

from relationship_graph import assertions


ROOT = Path(__file__).resolve().parents[1]


class GraphAssertionsTest(unittest.TestCase):
    def test_both_perspectives_are_joined_without_discarding_parallel_assertions(self):
        first = "A"
        second = "Id-with-punctuation,"
        shared = {"type": "relationship", "subject": {"id": first}, "object": {"id": second},
                  "direction": "outgoing", "role": "Schüler", "evidence": ["/api/v1/evidence/one"]}
        mirror = {**shared, "direction": "incoming", "role": "Lehrer"}
        redirect = {**mirror, "type": "source_redirect", "evidence": ["/api/v1/evidence/two"]}
        without_locator = {**shared, "evidence": []}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "catalogue.sqlite"
            db = sqlite3.connect(path)
            try:
                db.execute("create table items(entity_id text,kind text,seq integer,body blob)")
                for perspective, rows in [(first, [shared, shared, without_locator]),
                                          (second, [mirror, redirect, without_locator])]:
                    db.executemany("insert into items values (?, 'relationships', ?, ?)",
                                   [(perspective, index, zlib.compress(json.dumps(row).encode()))
                                    for index, row in enumerate(rows)])
                db.commit()
            finally:
                db.close()
            catalogue = SimpleNamespace(db=path, entity=lambda id: {"id": id, "relationships_count": 3 if id == first else 7})
            result = assertions(catalogue, second, first)
        self.assertEqual(result["perspective"], first)
        self.assertEqual([r["perspective"] for r in result["items"]], [first, first, first, second, second])
        self.assertEqual(result["items"][0]["other_projection"], {**mirror, "perspective": second})
        self.assertNotIn("other_projection", result["items"][1])
        self.assertEqual(result["items"][3]["type"], "source_redirect")


@unittest.skipUnless(shutil.which("node"), "Node is required to verify the browser export")
class GraphExportTest(unittest.TestCase):
    def test_exact_displayed_paths_parallel_assertions_and_offline_tables(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "graph.zip"
            subprocess.run(
                ["node", "--input-type=module", "-e", """
import assert from "node:assert/strict";
import {writeFile} from "node:fs/promises";
import {webcrypto} from "node:crypto";
import {combineProjections, displayedGraph, graphExport} from "./web/graph-export.mjs";

if (!globalThis.crypto) globalThis.crypto = webcrypto;
const focus = "A", target = "a";
const selection = {focus, target, links:"typed", direction:"either", family:"Event", offset:6, limit:6};
const data = {
  direct:[{from:focus, to:target, forward:["source_redirect"], reverse:["relationship"]}],
  via:[{id:"event", steps:[{from:focus, to:"event", forward:["contribution"], reverse:[]},
    {from:"event", to:target, forward:["property_event_context"], reverse:[]}]}],
  total:17, more:true,
};
const display = displayedGraph(focus, target, data);
const cards = new Map([
  [focus, {label:"=Test", type:"Person"}],
  [target, {label:"Johann, „DJ“", type:"Person"}],
  ["event", {label:"Workshop", type:"Event"}],
]);
const relation = (subject, object, type, direction, evidence = [], extra = {}) => ({
  type, direction, subject:{id:subject}, object:{id:object}, evidence, ...extra,
});
const reference = "/api/v1/evidence/local-1";
const row = relation(target, focus, "relationship", "incoming", [reference, reference], {
  role:"pupil", source_role:"Schüler", role_bearer:{id:focus}, recorded_date:{year:1786},
  source_direction_code:"1", controlled_term:{id:"/vocab/relationship-type/7"}, basis:{origin:"leipzig_catalogue_export"},
});
const redirect = relation(focus,target,"source_redirect","incoming",["/api/v1/evidence/redirect"]);
const mirrored = combineProjections(focus,target,
  {profile:{relationships_count:4}, relationships:[row, {...row, evidence:["/version/1/api/v1/evidence/local-2"]},
    relation(focus,target,"catalogue_link","outgoing")]},
  {profile:{relationships_count:8}, relationships:[{...row, direction:"outgoing", role:"teacher", source_role:"Lehrer",
    role_bearer:{id:target}, evidence:[reference,"/api/v1/evidence/shared-lookup"]}, redirect]});
assert.equal(mirrored.perspective, focus);
assert.equal(mirrored.items.length, 4);
assert.equal(mirrored.items[0].other_projection.role, "teacher");
assert.equal(mirrored.items[3].perspective, target);
const pairs = new Map([
  [[focus,target].join("/"), mirrored],
  [[focus,"event"].join("/"), {perspective:focus,items:[relation(focus,"event","contribution","outgoing")]}],
  [["event",target].join("/"), {perspective:"event",items:[relation("event",target,"property_event_context","outgoing")]}],
]);
const readAssertions = async (a,b) => pairs.get([a,b].join("/"));
const options = {selection, data, display, cards, readAssertions,
  topology:{edition:"ed-0123456789abcdef0123", sha256:"a".repeat(64), format:"openMusiXplora-relationship-topology/1"},
  selector:"1", language:"en", portable:true};
const zip = await graphExport(options);
assert.equal(zip.type, "application/zip");
const first = Buffer.from(await zip.arrayBuffer());
assert.deepEqual(first, Buffer.from(await (await graphExport(options)).arrayBuffer()));
await writeFile(process.argv[1], first);
await assert.rejects(graphExport({...options, readAssertions:async a => ({perspective:a, items:[]})}),
  /displayed relationship/);
""", str(path)],
                cwd=ROOT,
                check=True,
            )
            with ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(set(archive.namelist()), {"manifest.json", *manifest["files"]})
                for name, info in manifest["files"].items():
                    body = archive.read(name)
                    self.assertEqual(info["bytes"], len(body))
                    self.assertEqual(info["sha256"], sha256(body).hexdigest())
                graph = json.loads(archive.read("graph.json"))

                def table(name):
                    return list(csv.DictReader(StringIO(archive.read(name + ".csv").decode())))

                self.assertEqual(manifest["data_edition"]["fingerprint"], "ed-0123456789abcdef0123")
                self.assertIn("offset=6", manifest["graph_url"])
                self.assertEqual(manifest["selection"]["family"], "Event")
                self.assertEqual(manifest["counts"]["displayed_paths"], 2)
                self.assertEqual(manifest["counts"]["matching_paths"], 17)
                self.assertEqual(manifest["counts"]["relationships"], 5)
                self.assertFalse(manifest["construction"]["editorial_interpretations_included"])
                self.assertEqual({row["id"] for row in table("nodes")}, {"A", "a", "event"})
                self.assertEqual(table("nodes")[0]["label"], "'=Test")
                self.assertEqual(graph["nodes"][0]["label"], "=Test")
                connections = {row["id"]: row for row in table("connections")}
                reconstructed = [(row["path_id"], connections[row["connection_id"]]["from"],
                                  connections[row["connection_id"]]["to"]) for row in table("paths")]
                self.assertEqual(reconstructed, [("path-1", "A", "a"), ("path-2", "A", "event"), ("path-2", "event", "a")])
                assertions = table("relationships")
                self.assertEqual([(row["subject"], row["object"]) for row in assertions[:2]], [("a", "A"), ("a", "A")])
                self.assertEqual(assertions[0]["source_role"], "Schüler")
                self.assertEqual(assertions[0]["other_perspective"], "a")
                self.assertEqual(assertions[0]["other_source_role"], "Lehrer")
                self.assertEqual((assertions[2]["type"], assertions[2]["perspective"]), ("source_redirect", "a"))
                self.assertEqual(graph["relationships"][0]["assertion"]["recorded_date"], {"year": 1786})
                self.assertEqual([row["evidence_id"] for row in table("evidence")],
                                 ["local-1", "local-1", "shared-lookup", "local-2", "redirect"])
                self.assertEqual(table("evidence")[0]["evidence_api_url"],
                                 "https://musixplora.modavis.org/version/1/api/v1/evidence/local-1")
