"""Check a retained candidate through a private HTTP listener inside its proposed image."""
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread
from urllib.parse import quote
from urllib.request import urlopen

from catalogue import Catalogue, opened
from editions import Registry
from server import Handler


def check(folder, expected):
    cat = Catalogue(folder)
    registry = Registry(cat)
    if registry.active.id != expected:
        raise ValueError("Candidate fingerprint differs from the staging receipt")
    with opened(cat.db) as db:
        ident = db.execute("SELECT id FROM entities ORDER BY id LIMIT 1").fetchone()[0]
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        httpd.catalogue, httpd.editions = cat, registry
        worker = Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            origin = f"http://127.0.0.1:{httpd.server_port}"
            for path, key, value in (("/healthz", "status", "ok"),
                                      ("/api/v1/release", "release", cat.release),
                                      ("/api/v1/entities/" + quote(ident, safe=""), "id", ident)):
                with urlopen(origin + path, timeout=20) as response:
                    if json.load(response)[key] != value or response.headers["X-Catalogue-Edition"] != expected:
                        raise ValueError("Candidate response disagrees with the retained files: " + path)
            with urlopen(origin + "/en/id/" + quote(ident, safe=""), timeout=20) as response:
                if response.headers["X-Catalogue-Edition"] != expected or b"<html" not in response.read():
                    raise ValueError("Candidate failed the HTML record check")
        finally:
            httpd.shutdown()
            worker.join()
    print("Candidate checks passed for " + expected)


if __name__ == "__main__":
    check(Path(sys.argv[1]), sys.argv[2])
