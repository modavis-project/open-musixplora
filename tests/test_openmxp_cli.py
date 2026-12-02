import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from openmxp_cli.__main__ import main, make_client, parser
from openmxp_cli.client import Client, download
from openmxp_cli.console import Console


EDITION = "ed-0123456789abcdef0123"
OTHER_EDITION = "ed-1123456789abcdef0123"
RAW = "Musikgeschichte\n".encode()


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.server.requests.append(self.path)
        parsed = urlsplit(self.path)
        path = parsed.path.removeprefix("/version/1").removeprefix("/version/" + EDITION)
        if path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "https://example.invalid/")
            self.end_headers()
            return
        edition = EDITION
        media = "application/json"
        if path == "/api/v1/entities/A0001%20":
            data = {"id": "A0001 ", "type": "Person"}
        elif path in ("/api/v1/entities", "/moving"):
            if parsed.query == "cursor=1":
                data = {"items": [{"id": "second"}]}
                if path == "/moving":
                    edition = OTHER_EDITION
            else:
                data = {"items": [{"id": "A0001 ", "type": "Person", "label": "Music"}],
                        "next": f"/version/1{path}?cursor=1", "total": 2}
        elif path == "/api/v1/entities/A0001%20/object-history":
            data = {"events": [], "next": 200}
        elif path == "/healthz":
            data = {"status": "ok"}
        elif path == "/api/v1/editions":
            edition = OTHER_EDITION
            data = {"current": OTHER_EDITION, "editions": []}
        elif path == "/file":
            media = "text/plain"
            data = RAW
        else:
            self.send_error(404)
            return
        content = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Catalogue-Edition", edition)
        self.end_headers()
        self.wfile.write(content)


class CatalogueCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        cls.server.requests = []
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def cli(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["--base-url", self.origin, *args], interactive=False)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_search_combines_filters_and_follows_pinned_pages(self):
        code, output, error = self.cli("search", "music", "--param", "has=identifiers", "--pages", "2")
        self.assertEqual(code, 0, error)
        self.assertIn("has=identifiers", self.server.requests[-2])
        self.assertEqual(self.server.requests[-1], "/version/1/api/v1/entities?cursor=1")
        self.assertEqual([item["id"] for item in json.loads(output)["items"]], ["A0001 ", "second"])

    def test_original_identifier_retains_case_and_trailing_space(self):
        code, output, error = self.cli("--edition", "1", "record", "--", "A0001 ")
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)["id"], "A0001 ")
        self.assertTrue(self.server.requests[-1].endswith("/A0001%20"))

    def test_object_history_returns_its_own_envelope(self):
        code, output, error = self.cli("record", "A0001 ", "--section", "object-history", "--cursor", "100")
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)["next"], 200)
        self.assertTrue(self.server.requests[-1].endswith("?cursor=100"))

    def test_sequence_rejects_an_edition_change(self):
        with self.assertRaisesRegex(ValueError, "edition changed"):
            Client(self.origin).pages("/moving", 2)

    def test_status_distinguishes_selected_edition_from_current(self):
        code, output, error = self.cli("--edition", "1", "status")
        self.assertEqual(code, 0, error)
        data = json.loads(output)
        self.assertEqual(data["current"], OTHER_EDITION)
        self.assertEqual(data["selection"], EDITION)

    def test_cross_origin_redirect_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "different origin"):
            Client(self.origin).json("/redirect")

    def test_verified_download_leaves_no_bad_output_and_refuses_an_overwrite(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "test.txt"
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                download(Client(self.origin), "/file", path, len(RAW), "0" * 64)
            self.assertFalse(path.exists())
            result = download(Client(self.origin), "/file", path, len(RAW), hashlib.sha256(RAW).hexdigest())
            self.assertEqual(result["edition"], EDITION)
            with self.assertRaises(FileExistsError):
                download(Client(self.origin), "/file", path, len(RAW), hashlib.sha256(RAW).hexdigest())
            self.assertEqual(path.read_bytes(), RAW)

    def test_guided_search_keeps_the_edition_and_exact_identifier(self):
        root = parser()
        settings = root.parse_args(["--base-url", self.origin])
        calls = []
        console = Console(root, lambda argv, **_options: calls.append(argv), settings, make_client)
        with contextlib.redirect_stdout(io.StringIO()), patch("builtins.input", side_effect=("Person", "", "1")):
            console.onecmd("find Music")
        self.assertEqual(calls[0][-5:], ["--edition", EDITION, "record", "--", "A0001 "])
        error = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(error):
            with patch("builtins.input", side_effect=("Person", "", "wrong")):
                console.onecmd("find Music")
        self.assertIn("Choose a displayed result number.", error.getvalue())

    def test_guided_release_restoration_preserves_operator_paths(self):
        root = parser()
        cases = [
            (["6", "/new site", "3", "/edition 1.zip", "", "/source"], "static", Path("/edition 1.zip"), False),
            (["7", "/new server", "2", "yes", ""], "server", None, True)]
        for answers, group, archive, bind in cases:
            calls = []
            console = Console(root, lambda argv, **_: calls.append(argv), root.parse_args([]), make_client)
            with self.subTest(group=group), contextlib.redirect_stdout(io.StringIO()), patch("builtins.input", side_effect=answers):
                console.onecmd("setup")
            options = root.parse_args(calls[0])
            self.assertEqual((options.command, options.output, options.archive, options.bind_links),
                             (group, Path(answers[1]), archive, bind))

    def test_guided_static_setup_runs_a_plan_with_exact_paths(self):
        root = parser()
        calls = []
        console = Console(root, lambda argv, **_options: calls.append(argv), root.parse_args([]), make_client)
        with contextlib.redirect_stdout(io.StringIO()), patch("builtins.input", side_effect=(
            "5", "/edition 1", "/archives", "/new site", "/scratch", "a" * 64, "/source checkout",
        )):
            console.onecmd("setup")
        options = root.parse_args(calls[0])
        self.assertFalse(options.execute)
        self.assertEqual(str(options.edition), "/edition 1")
        self.assertEqual(str(options.site), "/new site")
        self.assertEqual(str(options.project_root), "/source checkout")


if __name__ == "__main__":
    unittest.main()
