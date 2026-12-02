from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
import zipfile

from build_portable_records import json_bytes, write_blocks
from portable_records import FORMAT, PortableRecords, sibling_archive


def fixture(folder):
    records = [(key, json_bytes({"profile": {"id": key}, "label": "é"})) for key in (" A", "B", "b", "b ")]
    evidence = [("ev-0", json_bytes({"evidence_id": "ev-0", "source_row": 0}))]
    archive = folder / "records.zip"
    with zipfile.ZipFile(archive, "w") as z:
        blocks = {"records": write_blocks(z, "records", records, target_size=70),
                  "evidence": write_blocks(z, "evidence", evidence)}
    data = archive.read_bytes()
    descriptor = {"format": FORMAT, "edition": {"number": 9}, "archive": {"name": archive.name, "bytes": len(data),
                  "sha256": sha256(data).hexdigest()}, "counts": {"records": 4, "evidence": 1}, "blocks": blocks}
    index = folder / "index.json"
    index.write_bytes(json_bytes(descriptor))
    return index


@contextmanager
def server(folder, mode):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            name = self.path.rsplit("/", 1)[-1]
            data = (folder / name).read_bytes()
            byterange = self.headers.get("Range")
            if name == "records.zip":
                requests.append(byterange)
            if name == "records.zip" and mode == "corrupt":
                data = bytes(byte ^ 1 for byte in data)
            if byterange and mode in ("ranges", "wrong-range"):
                start, end = map(int, byterange.removeprefix("bytes=").split("-"))
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(data) + (mode == 'wrong-range')}")
                data = data[start:end + 1]
            else:
                self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}/index.json", requests
        finally:
            http.shutdown()
            thread.join()


class PortableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.index = fixture(self.folder)
        self.pin = sha256(self.index.read_bytes()).hexdigest()

    def test_exact_ids_bytes_and_zip_interoperability(self):
        with PortableRecords(self.index) as reader, zipfile.ZipFile(self.folder / "records.zip") as z:
            for key in (" A", "B", "b", "b "):
                self.assertEqual(reader.get_bytes(key), json_bytes({"profile": {"id": key}, "label": "é"}))
            self.assertEqual(reader.get("ev-0", "evidence")["source_row"], 0)
            receipt = reader.receipt("b ")
            self.assertEqual(receipt["representation"]["sha256"], sha256(reader.get_bytes("b ")).hexdigest())
            self.assertEqual(receipt["index_sha256"], self.pin)
            self.assertEqual(receipt["edition"]["number"], 9)
            for key in ("A", "B ", "b  "):
                with self.assertRaises(KeyError):
                    reader.get(key)
            for row in reader.index["blocks"]["records"]:
                self.assertEqual(reader.member(row), z.read(row["member"]))
            with self.assertRaises(ValueError):
                write_blocks(z, "records", [("b", b"{}\n"), ("B", b"{}\n")])

    def test_source_address_and_pinned_metadata(self):
        self.assertEqual(sibling_archive("https://zenodo.org/api/records/99/files/index.json/content", "records.zip"),
                         "https://zenodo.org/api/records/99/files/records.zip/content")
        with self.assertRaises(ValueError):
            PortableRecords("https://example.org/index.json")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            PortableRecords(self.index, index_sha256="0" * 64)

    def test_one_range_over_http_rejects_a_mismatched_content_range(self):
        with server(self.folder, "ranges") as (url, calls), PortableRecords(url, index_sha256=self.pin) as r:
            self.assertEqual(r.get("b ")["profile"]["id"], "b ")
            entry = r.index["blocks"]["records"][-1]
            self.assertEqual(calls, [f"bytes={entry['offset']}-{entry['offset'] + entry['compressed_bytes'] - 1}"])
        with server(self.folder, "wrong-range") as (url, _), PortableRecords(url, index_sha256=self.pin) as r:
            with self.assertRaisesRegex(ValueError, "Content-Range"):
                r.get("b ")

    def test_no_range_whole_archive_requires_budget_verifies_digest_and_caches(self):
        size = (self.folder / "records.zip").stat().st_size
        with server(self.folder, "whole") as (url, calls):
            with PortableRecords(url, index_sha256=self.pin, full_download_limit=size - 1) as r:
                with self.assertRaisesRegex(ValueError, "full archive"):
                    r.get("B")
            with PortableRecords(url, index_sha256=self.pin, full_download_limit=size) as r:
                self.assertEqual([r.get(k)["profile"]["id"] for k in ("B", "b")], ["B", "b"])
                self.assertEqual(len(calls), 2)
        with server(self.folder, "corrupt") as (url, _), PortableRecords(url, index_sha256=self.pin, full_download_limit=size) as r:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                r.get("B")

    def test_bad_member_is_never_returned(self):
        data = json.loads(self.index.read_bytes())
        data["blocks"]["records"][0]["sha256"] = "0" * 64
        self.index.write_bytes(json_bytes(data))
        with PortableRecords(self.index) as r:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                r.get(" A")
