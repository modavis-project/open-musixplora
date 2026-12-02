import gzip
import hashlib
import io
import json
import posixpath
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
import zlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from export_release import run, triples_for_relation
from static_mirror import render, key_for, relative, row_html


class Links(HTMLParser):
    def __init__(self):
        super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        self.links.extend(value for key,value in attrs if key in ("href","src") and value)


def packed(v):
    return zlib.compress(json.dumps(v).encode())


def miniature(path):
    db=sqlite3.connect(path)
    db.executescript("""
    create table meta(key,value);create table entities(id primary key,status,profile);
    create table items(entity_id,kind,seq,body,primary key(entity_id,kind,seq));
    create table evidence_records(id primary key,row_sha256);create table evidence_catalogue(token,category,source_sha256);
    create table vocabulary(id primary key,body);""")
    db.executemany("insert into meta values(?,?)",[("release","local-test"),("source_snapshot","frozen")])
    registry = hashlib.sha256()
    for name in ("vocabulary.py", "vocabulary-data.json"):
        registry.update((Path(__file__).resolve().parents[1] / name).read_bytes())
    db.execute("insert into meta values('vocabulary_hash',?)",(registry.hexdigest(),))
    db.execute("insert into evidence_catalogue values('abcdef','Names',?)",("f"*64,))
    db.execute("insert into evidence_records values('abcdef-17',?)",("e"*64,))
    records={"b2817":"A lower-case original ID","B2817":"A different upper-case original ID","c0132 ":"ID ending in a space"}
    for ident,label in records.items():
        db.execute("insert into entities values(?,?,?)",(ident,"master",packed({"id":ident,"type":"Person","label":label})))
    term={"id":"/vocab/music-occupation/12.01.01.","scheme":"music-occupation","code":"12.01.01.","labels":{"de":"Komponist","en":"composer"},"aliases":{},"translation_status":"available"}
    db.execute("insert into vocabulary values(?,?)",(term["id"],packed(term)))
    for seq,o in enumerate(["B2817","c0132 "]):
        rel={"subject":{"id":"b2817","type":"Person","label":records["b2817"],"url":"/api/v1/entities/b2817"},"object":{"id":o,"type":"Person","label":records[o],"url":"/api/v1/entities/"+o},"type":"catalogue_link","direction":"outgoing","term_status":"unspecified","evidence":["/api/v1/evidence/abcdef-17"]}
        db.execute("insert into items values(?,?,?,?)",("b2817","relationships",seq,packed(rel)))
    for seq,text in enumerate(("Musicus","Concert-Meister","suonador da camera di violoncello")):
        item={"type":"historical_occupation_or_title","category":"classification","value":text,"evidence":["/api/v1/evidence/abcdef-17"]}
        db.execute("insert into items values(?,?,?,?)",("b2817","statements",seq,packed(item)))
    db.execute("insert into items values(?,?,?,?)",("b2817","evidence",0,packed({"id":"abcdef-17","collection":"Names","source_row":17,"href":"/api/v1/evidence/abcdef-17"})))
    db.commit();db.close()


class ReleaseDownloads(unittest.TestCase):
    def test_unresolved_source_target_preserves_exact_wording(self):
        r={"subject":{"id":"b1316","label":"Bach","type":"Person","url":"/api/v1/entities/b1316"},
           "object":{"id":"b0524 ","label":"b0524 ","type":"Entity"},
           "direction":"outgoing","type":"catalogue_link","evidence":["/api/v1/evidence/abcdef-17"]}
        nt=triples_for_relation("b1316",0,r)
        self.assertIn('unresolvedObject> "b0524 " .',nt)
        self.assertNotIn('/id/b0524%20>',nt)
        html=row_html("en","relationships",r,{"b1316"})
        self.assertIn("b0524 ",html)
        self.assertNotIn(key_for("b0524 "),html)
        self.assertIn('href="../../e/abcdef/17.json#/abcdef-17"',html)
        target=relative(r,{"b1316"})["object"]
        self.assertEqual(target["id"],"b0524 ")
        self.assertEqual(target["target_status"],"unresolved_source_target")
        self.assertNotIn("local_json",target)

    def test_downloads_and_offline_links(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=root/"catalogue.sqlite";miniature(db)
            run(root);downloads=root/"downloads"
            manifest=json.loads((downloads/"manifest.json").read_text())
            for f in manifest["files"]:
                data=(downloads/f["name"]).read_bytes()
                self.assertEqual(len(data),f["bytes"])
                self.assertEqual(hashlib.sha256(data).hexdigest(),f["sha256"])
            distinct_rows = len(gzip.decompress((downloads/"evidence.jsonl.gz").read_bytes()).splitlines())
            self.assertEqual(json.loads((downloads/"dataset.json").read_bytes())["counts"]["distinct_evidence_rows"], distinct_rows)
            self.assertEqual(gzip.decompress((downloads/"catalogue.sqlite.gz").read_bytes()),db.read_bytes())
            profiles=[json.loads(r) for r in gzip.decompress((downloads/"catalogue.jsonl.gz").read_bytes()).splitlines()]
            self.assertEqual([r["profile"]["id"] for r in profiles],["B2817","b2817","c0132 "])
            self.assertEqual(len(profiles[1]["relationships"]),2)
            self.assertEqual(profiles[1]["statements"][2]["value"],"suonador da camera di violoncello")
            self.assertIn(b"subject",gzip.decompress((downloads/"relationships.nt.gz").read_bytes()))
            with zipfile.ZipFile(downloads/"catalogue-csv.zip") as z:
                self.assertIsNone(z.testzip());self.assertIn(b"Concert-Meister",z.read("statements.csv"))
            # Run the shipped kit in isolation, as a researcher would after download.
            kit=root/"kit";kit.mkdir()
            with zipfile.ZipFile(downloads/"static-mirror-kit.zip") as z:
                z.extractall(kit)
            recovered=kit/"recovered.sqlite"
            recovered.write_bytes(gzip.decompress((downloads/"catalogue.sqlite.gz").read_bytes()))
            offline=root/"from-kit.tar.gz"
            subprocess.run([sys.executable,"-I","-c",
                            "import runpy,sys;sys.path.insert(0,'.');sys.argv=['static_mirror.py',*sys.argv[1:]];runpy.run_path('static_mirror.py',run_name='__main__')",
                            str(recovered),str(offline),"--page-size","1"],cwd=kit,check=True,capture_output=True)
            archive=root/"static.tar.gz";render(db,archive,page_size=1)
            self.assertEqual(offline.read_bytes(),archive.read_bytes())
            with tarfile.open(archive) as tar:
                paths={m.name for m in tar}
                self.assertIn("id/"+key_for("B2817")+"/index.html",paths)
                self.assertIn("id/b2817/index.html",paths)
                self.assertNotEqual(key_for("B2817"),key_for("b2817"))
                for path in paths:
                    if path.endswith(".html"):
                        parser=Links();parser.feed(tar.extractfile(path).read().decode())
                        for href in parser.links:
                            target=urlsplit(href)
                            if target.scheme or target.netloc or not target.path: continue
                            local=posixpath.normpath(posixpath.join(posixpath.dirname(path),target.path))
                            self.assertIn(local,paths,(path,href))
                path="id/b2817/data.json";data=json.load(tar.extractfile(path))
                citation = data["profile"]["citation"]
                self.assertEqual(citation["source_version"], "local-test")
                self.assertEqual(citation["archive_path"], "id/b2817/index.html")
                escaped = json.load(tar.extractfile("id/" + key_for("c0132 ") + "/data.json"))
                self.assertTrue(escaped["profile"]["citation"]["source_url"].endswith("/version/local-test/id/c0132%20"))
                entry = tar.extractfile(citation["archive_path"]).read().decode()
                self.assertIn('id="en-citation"', entry)
                self.assertIn("Zitierempfehlung", entry)
                self.assertIn('../../evidence.html#de', entry)
                self.assertIn('Reading source references', tar.extractfile("evidence.html").read().decode())
                statement = tar.extractfile("id/b2817/statements-2.html").read().decode()
                self.assertIn('href="../../e/abcdef/17.json#/abcdef-17"', statement)
                page=data["collections"]["statements"];all_items=[]
                while True:
                    all_items+=page["items"]
                    if not page["next"]:break
                    page=json.load(tar.extractfile("id/b2817/"+page["next"]))
                self.assertEqual(all_items[-1]["value"],"suonador da camera di violoncello")
                self.assertEqual(len(all_items),3)
                self.assertEqual(len(json.load(tar.extractfile("exceptional-routes.json"))),2)
                self.assertIn("abcdef-17",json.load(tar.extractfile("e/abcdef/17.json")))
