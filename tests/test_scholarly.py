import csv
from contextlib import closing
import io
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from build_release import pack
from catalogue import Catalogue, SECTIONS
from discovery import build
from export_release import HEADERS, tabulate
from graph import profile_node
from ops.retain_ids import prepare
from ops.scholarly import content_id, original_ids, prepare_release
from test_editions import bundle


class OriginalIdentifiers(unittest.TestCase):
    def test_content_identity_is_independent_of_packaging(self):
        with tempfile.TemporaryDirectory() as workspace:
            original = bundle(Path(workspace), 1)
            initial = content_id(original)
            for path in [original / "downloads/manifest.json", original / "vocabulary-data.json",
                         original / "public-data/place-snapshot.json"]:
                path.write_text(json.dumps(json.loads(path.read_bytes()), sort_keys=True, indent=4))
            self.assertEqual(initial, content_id(original))
            with closing(sqlite3.connect(original / "catalogue.sqlite")) as db, db:
                db.execute("update evidence_records set row_sha256=?", ("0"*64,))
            self.assertNotEqual(initial, content_id(original))

    def test_withdrawal_and_merge_retain_exact_originals(self):
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            old = bundle(root, 1)
            new = bundle(root, 2)
            # Three synthetic historical records, including one that only appeared in the place snapshot.
            with closing(sqlite3.connect(old / "catalogue.sqlite")) as db, db:
                for ident in ("P ", "p"):
                    doc = {"id": ident, "type": "Person", "label": "Old label"}
                    db.execute("insert into entities values(?, 'Person','Old label','master',?)", (ident, pack(doc)))
            snapshot = old / "public-data/place-snapshot.json"
            data = json.loads(snapshot.read_bytes())
            data["places"]["P1"] = {"role_groups": [{"members": [{"id": "J", "catalogue_status": "unresolved",
                                                                  "type": "Person", "label": "July member"}]}]}
            snapshot.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "previously issued"):
                prepare_release(new, old)
            reasons = {"en":"Duplicate identification.", "de":"Doppelte Erfassung."}
            decisions = {"P ": {"status":"merged","replacement_id":"A b","reason":reasons},
                         "p": {"status":"withdrawn","reason":reasons}, "J": {"status":"withdrawn","reason":reasons}}
            output = root / "prepared"
            output.mkdir()
            target = output / "catalogue.sqlite"
            invalid = {**decisions, "P ": {**decisions["P "], "replacement_id":"P "}}
            with self.assertRaisesRegex(ValueError, "active catalogue record"):
                prepare(old, new, invalid, target)
            self.assertFalse(target.exists())
            self.assertEqual(prepare(old, new, decisions, target), 3)
            with self.assertRaises(FileExistsError):
                prepare(old, new, decisions, target)
            self.assertEqual(original_ids(new), {"A b"})
            for name in ("public-data", "downloads"):
                shutil.copytree(new / name, output / name)
            shutil.copyfile(new / "vocabulary-data.json", output / "vocabulary-data.json")
            build(output)
            self.assertEqual(prepare_release(output,old)["original_ids"],4)
            cat = Catalogue(output)
            legacy = cat.entity("P ")
            self.assertEqual(legacy["catalogue_history"], {"previous":"/version/1/id/P%20","replacement":"/id/A%20b",
                                                          "status":"merged","reason":reasons})
            self.assertEqual(cat.entity("J")["label"], "July member")
            self.assertEqual(cat.entity("p")["record_status"], "historical_notice")
            self.assertTrue(profile_node(legacy)["http://purl.org/dc/terms/isReplacedBy"]["@id"].endswith("/id/A%20b"))
            buffers = {name: io.StringIO() for name in HEADERS}
            rdf = io.StringIO()
            tabulate(legacy, {k:[] for k in SECTIONS}, {k:csv.writer(v) for k,v in buffers.items()}, rdf)
            self.assertIn("/version/1/id/P%20", buffers["catalogue_history"].getvalue())
            self.assertIn("isReplacedBy", rdf.getvalue())
            (output / "edition.json").write_text('{"number": 2}')
            # A subsequent rebuild keeps the original decision and reference to edition 1.
            self.assertEqual(prepare(output,new,{},root / "next.sqlite"),3)
