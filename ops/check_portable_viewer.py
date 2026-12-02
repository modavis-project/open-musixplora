"""Exercise a complete local edition in Chromium, including range and checksum failures."""

import argparse
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portable_records import PortableRecords
from portable_viewer import render


@contextmanager
def serve(package, *, cors=None, viewer=None):
    """Loopback static file hosting with single-range support for the test archive."""
    ranges = []

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path.startswith("/record.html") and viewer is not None:
                data = viewer.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if self.path != "/records.zip":
                return super().do_GET()
            match = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
            size = (package / "records.zip").stat().st_size
            if not match or not (0 <= int(match[1]) <= int(match[2]) < size):
                self.send_error(416)
                return
            start, end = map(int, match.groups())
            ranges.append([start, end])
            mode = cors["mode"] if cors else "same-origin"
            self.send_response(200 if mode == "full-response" else 206)
            if cors:
                self.send_header("Access-Control-Allow-Origin", "*")
                if mode in {"exposed", "wrong-range"}:
                    self.send_header("Access-Control-Expose-Headers", "Content-Range")
            declared_start = start + 1 if mode == "wrong-range" else start
            self.send_header("Content-Range", f"bytes {declared_start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Content-Type", "application/zip")
            self.end_headers()
            with (package / "records.zip").open("rb") as archive:
                archive.seek(start)
                data = archive.read(end - start + 1)
                if mode == "corrupt":
                    data = bytes([data[0] ^ 1]) + data[1:]
                self.wfile.write(data)

    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Handler, directory=str(package))
    ) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/record.html", ranges
        finally:
            server.shutdown()
            thread.join()


def check(package, browser_path=None):
    from playwright.sync_api import sync_playwright

    with (
        serve(package) as (url, ranges),
        PortableRecords(package / "index.json") as reader,
        sync_playwright() as p,
    ):
        browser = p.chromium.launch(executable_path=browser_path)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        failures = []
        page.on("pageerror", lambda e: failures.append(str(e)))
        receipt = []
        example = "s4164"
        example_label = "Johann Heinrich Silbermann"
        first_source = reader.get(example)["evidence"][0]["id"]
        for field, key, lang in [
            ("id", example, "de"),
            ("evidence", first_source, "de"),
            ("id", "c0132 ", "en"),
        ]:
            before = len(ranges)
            page.goto(url + "?" + urlencode({field: key, "lang": lang}))
            page.locator("#result:visible").wait_for(timeout=15000)
            result = page.locator("#result")
            raw = result.locator("a[download]").get_attribute("href")
            # Compare the exact downloaded bytes, including the final LF, against the standalone reader.
            restored = page.evaluate(
                """async url => Array.from(new Uint8Array(await crypto.subtle.digest(
                    'SHA-256', await (await fetch(url)).arrayBuffer())), x=>x.toString(16).padStart(2,'0')).join('')""",
                raw,
            )
            kind = "records" if field == "id" else "evidence"
            assert restored == sha256(reader.get_bytes(key, kind)).hexdigest()
            assert len(ranges) == before + 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator("#key").input_value() == key
            if key == example:
                assert page.locator("#label").inner_text() == example_label
                relationships = page.locator("#catalogue-relationships")
                relationships.locator(":scope > summary").press("Enter")
                target = page.locator(".relationship-path a[href*='id=s3186']")
                row = relationships.locator(":scope > ul > li").filter(has=target)
                row.wait_for(state="visible", timeout=3000)
                row.locator(".catalogue-sources > summary").press("Enter")
                row.locator("a[href*='evidence=6a65fa28ae977afe23c1c322-19527']").wait_for(
                    state="visible", timeout=3000
                )
            receipt.append(
                {
                    "id": key,
                    "kind": kind,
                    "range": ranges[-1],
                    "record_sha256": restored,
                }
            )
        # A host returning the entire ZIP instead of the requested range must never be retried.
        for file, expected, respond in (
            (
                "records.zip",
                "byte range",
                lambda route: route.fulfill(status=200, body=b""),
            ),
            (
                "index.json",
                "integrity",
                lambda route: route.fulfill(status=200, body=b"{}"),
            ),
        ):
            before = len(ranges)
            page.route("**/" + file, respond)
            page.goto(url + "?" + urlencode({"lang": "en", "id": example}))
            page.locator("#status.error").wait_for()
            assert expected in page.locator("#status").inner_text()
            assert page.locator("#offline").evaluate("el=>el.open")
            assert not page.locator("#result").is_visible() and len(ranges) == before
            page.unroute("**/" + file, respond)
        # Chrome actually applies CORS filtering between these two distinct loopback origins.
        options = {"mode": "hidden"}
        with serve(package, cors=options) as (remote_base, remote_ranges):
            mirror = remote_base.replace("/record.html", "/records.zip")
            template = render(
                sha256((package / "index.json").read_bytes()).hexdigest(), mirror
            )
            with serve(package, viewer=template) as (viewer, local_ranges):
                for mode in (
                    "hidden",
                    "exposed",
                    "corrupt",
                    "wrong-range",
                    "full-response",
                ):
                    options["mode"] = mode
                    before = len(remote_ranges)
                    page.goto(viewer + "?" + urlencode({"lang": "en", "id": example}))
                    if mode in ("hidden", "exposed"):
                        page.locator("#result:visible").wait_for()
                        assert page.locator("#label").inner_text() == example_label
                        assert (
                            "could not read" in page.locator("#status").inner_text()
                        ) == (mode == "hidden")
                        raw = page.locator("#result a[download]").get_attribute("href")
                        payload = page.evaluate(
                            "url=>fetch(url).then(r=>r.text())", raw
                        )
                        assert payload.encode() == reader.get_bytes(example)
                    else:
                        page.locator("#status.error").wait_for()
                        assert not page.locator("#result").is_visible()
                        assert (
                            "integrity" if mode == "corrupt" else "byte range"
                        ) in page.locator("#status").inner_text()
                    assert not local_ranges and len(remote_ranges) == before + 1
                    receipt.append(
                        {
                            "cors_mode": mode,
                            "outcome": "verified"
                            if mode in ("hidden", "exposed")
                            else "rejected",
                        }
                    )
        assert not failures, failures
        browser.close()
        return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument(
        "--browser", help="Optional path to an installed Chromium or Chrome executable"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            check(args.package.resolve(), args.browser), ensure_ascii=False, indent=2
        )
    )
