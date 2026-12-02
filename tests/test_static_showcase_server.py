from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import json
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ops.serve_static_showcase import StaticFiles, reusable_server


class Quiet(StaticFiles):
    def log_message(self, *args):
        pass


class StaticServerTests(unittest.TestCase):
    def test_plain_files_original_paths_and_ranges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "showcase"
            sub = root / "catalogue"
            sub.mkdir(parents=True)
            (sub / "index.html").write_text("catalogue")
            (sub / "source.zip").write_bytes(b"0123456789")
            outside = root.parent / "outside.json"
            outside.write_text("private")
            (root / "outside.json").symlink_to(outside)
            with ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=str(root))) as server:
                worker=Thread(target=server.serve_forever,daemon=True)
                worker.start()
                try:
                    url=f"http://127.0.0.1:{server.server_port}/catalogue/"
                    with urlopen(url) as response:
                        self.assertEqual(response.read(),b"catalogue")
                    for value, expected, interval in [("bytes=2-4",b"234","2-4"),("bytes=-2",b"89","8-9"),
                                                      ("bytes=8-",b"89","8-9")]:
                        req=Request(url+"source.zip",headers={"Range": value})
                        with urlopen(req) as response:
                            self.assertEqual(response.status,206)
                            self.assertEqual(response.headers.get("Content-Range"),f"bytes {interval}/10")
                            self.assertEqual(response.read(),expected)
                    with self.assertRaises(HTTPError) as error:
                        urlopen(Request(url+"source.zip",headers={"Range":"bytes=30-31"}))
                    self.assertEqual(error.exception.code,416)
                    error.exception.close()
                    with self.assertRaises(HTTPError) as error:
                        urlopen(url+"../outside.json")
                    self.assertEqual(error.exception.code,404)
                    error.exception.close()
                finally:
                    server.shutdown()
                    worker.join()


    def test_restart_reuses_only_the_same_edition_and_site(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            site_dir = root / "catalogue/version/1"
            site_dir.mkdir(parents=True)
            state = root / "last.port"
            registry = {"format": "openMusiXplora-static-editions/1", "current": 1,
                        "editions": [{"number": 1, "id": "ed-example"}]}
            config = {"edition": registry["editions"][0], "indexSha256": "a" * 64,
                      "native": {"mode": "loose", "base": "../../../downloads/native/"}}
            config_path = Path("catalogue/version/1/site.json")
            (root / "catalogue/editions.json").write_text(json.dumps(registry))
            (root / config_path).write_text(json.dumps(config))
            other = root / "other"
            (other / config_path.parent).mkdir(parents=True)
            (other / config_path).write_text(json.dumps({**config, "native": {"mode": "blocks"}}))
            (other / "catalogue/editions.json").write_text(json.dumps(registry))
            with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(other))) as occupied:
                worker = Thread(target=occupied.serve_forever)
                worker.start()
                try:
                    server, port = reusable_server(root, occupied.server_port, state)
                    self.assertNotEqual(port, occupied.server_port)
                    with server:
                        serving = Thread(target=server.serve_forever)
                        serving.start()
                        try:
                            self.assertEqual(reusable_server(root, occupied.server_port, state), (None, port))
                            self.assertEqual(reusable_server(root, port, state), (None, port))
                        finally:
                            server.shutdown()
                            serving.join()
                finally:
                    occupied.shutdown()
                    worker.join()
