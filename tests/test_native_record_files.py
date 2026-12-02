import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from urllib.parse import quote
import zipfile

from build_portable_records import json_bytes, write_blocks
from build_record_files import FORMAT, MANIFEST, build, member_path, verify
from portable_records import FORMAT as PORTABLE_FORMAT
from release_stream import digest


class RecordFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        ids = [" f030", "B2817", "b2817", "aux", "f0394", "c0132 ", "<b>Stum", "x/y", "e\u0301", "é", "\ue001", "😀"]
        self.data = {key: json_bytes({"profile":{"id":key, "label": "Test " + key}, "relationships":[]}) for key in sorted(ids)}
        archive = self.dir / "records.zip"
        with zipfile.ZipFile(archive,"w") as z:
            blocks = write_blocks(z, "records", self.data.items(), target_size=120)
        self.index = self.dir / "index.json"
        self.index.write_bytes(json_bytes({
            "format": PORTABLE_FORMAT, "edition":{"id":"ed-demo","number":1,"issued":"2026-11-20"},
            "archive":{"name":"records.zip","bytes":archive.stat().st_size,"sha256":digest(archive)},
            "counts":{"records":len(ids),"evidence":0},"blocks":{"records":blocks,"evidence":[]}
        }))
        self.folder = self.dir / "native"
        self.manifest = build(self.index, self.folder, index_sha256=digest(self.index), loose=True, count_limit=3)

    def test_original_bytes_roundtrip_in_zip_and_static_tree(self):
        self.assertEqual(FORMAT,self.manifest["format"])
        self.assertEqual(verify(self.folder / MANIFEST,self.index,loose=True), len(self.data))
        self.assertEqual(len(self.manifest["shards"]),4)
        for key, raw in self.data.items():
            self.assertEqual((self.folder / member_path(key)).read_bytes(),raw)
        names = [member_path(k) for k in self.data]
        self.assertEqual(len({n.casefold() for n in names}),len(names))
        self.assertTrue(member_path("f0394").endswith("/f0394.json"))
        self.assertTrue(member_path("B2817").endswith("/~4232383137.json"))
        with self.assertRaises(FileExistsError):
            build(self.index,self.folder,index_sha256=digest(self.index))

    def test_corrupt_or_missing_files_fail_verification(self):
        file = self.folder / member_path("f0394")
        file.write_text("{}")
        with self.assertRaisesRegex(ValueError, "Loose JSON"):
            verify(self.folder / MANIFEST,self.index,loose=True)
        (self.folder / self.manifest["shards"][0]["name"]).write_text("invalid")
        with self.assertRaisesRegex(ValueError,"checksum or size"):
            verify(self.folder / MANIFEST,self.index)

    def test_shards_are_reproducible(self):
        other = self.dir / "copy"
        build(self.index,other,index_sha256=digest(self.index),count_limit=3)
        for f in self.folder.iterdir():
            if f.is_file():
                self.assertEqual(f.read_bytes(),(other / f.name).read_bytes())
        self.assertFalse((other / "records").exists())

    @unittest.skipUnless(shutil.which("node"), "JavaScript runtime required")
    def test_browser_links_are_byte_exact_for_original_ids(self):
        source = Path(__file__).resolve().parents[1] / "web/native-record-links.js"
        script = """
        import {readFileSync} from 'node:fs';
        const source = readFileSync(process.argv[1]).toString('base64');
        const links = await import('data:text/javascript;base64,' + source);
        const {manifest, keys, renamed} = JSON.parse(readFileSync(0,'utf8'));
        const results=keys.map(id => [links.recordMember(id),links.recordFileURL(id,'https://example.org/project/'),
                                     links.zenodoMemberURL(id,manifest,1234),links.zenodoMemberURL(id,manifest,1234,renamed)]);
        process.stdout.write(JSON.stringify(results));
        """
        renamed = {row["name"]: "Musik (é) + " + row["name"] for row in self.manifest["shards"]}
        result = subprocess.run(["node","--input-type=module","-e",script,str(source)],
                                input=json.dumps({"manifest":self.manifest,"keys":list(self.data),"renamed":renamed}),
                                text=True,capture_output=True,check=True)
        for identifier, (member,absolute,zenodo,renamed_url) in zip(self.data,json.loads(result.stdout), strict=True):
            expected = member_path(identifier)
            self.assertEqual(member,expected)
            self.assertEqual(absolute, "https://example.org/project/" + expected)
            shard = next(s for s in self.manifest["shards"] if s["first"] <= identifier <= s["last"])
            self.assertEqual(zenodo,f"https://zenodo.org/records/1234/files/{shard['name']}/container/{expected}")
            self.assertEqual(renamed_url,
                             f"https://zenodo.org/records/1234/files/{quote(renamed[shard['name']], safe='')}/container/{expected}")
