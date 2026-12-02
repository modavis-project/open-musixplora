"""Exercise retained edition URLs on a restored service with outbound connections disabled."""
import argparse
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import sys
from threading import Thread
from urllib.parse import quote
from urllib.request import Request, ProxyHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalogue import Catalogue, opened
from editions import LiveRegistry
from navigator_links import EDITION
from ops.check_citations import check as check_citations
from server import Handler


class Quiet(Handler):
    def log_message(self, *args):
        pass


def only_loopback(event, args):
    if event == "socket.connect":
        if not isinstance(args[1], tuple) or args[1][0] not in ("localhost", "127.0.0.1", "::1"):
            raise PermissionError("Only loopback is available in the recovery drill")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    root = parser.parse_args().archives
    sys.addaudithook(only_loopback)
    state = json.loads((root / "published.json").read_bytes())
    key = state["current"]
    number = state["editions"][key]["number"]
    cat = Catalogue(root / key)
    with ThreadingHTTPServer(("127.0.0.1", 0), Quiet) as httpd:
        httpd.catalogue = cat
        httpd.editions = LiveRegistry(cat, root)
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{httpd.server_port}"
            citations = {"checks": 0}
            opener = build_opener(ProxyHandler({}))
            def read(path, **headers):
                with opener.open(Request(origin + path, headers=headers), timeout=10) as res:
                    return res.status, res.headers, res.read()

            audited = []
            for ident, edition in state["editions"].items():
                folder = root / ident
                prefix = f"/version/{edition['number']}"
                with opened(folder / "catalogue.sqlite") as db:
                    example = db.execute("select id from entities order by id limit 1").fetchone()[0]
                record = prefix + "/id/" + quote(example, safe="")
                status, _, raw = read(record, Accept="application/json")
                if status != 200 or json.loads(raw)["id"] != example:
                    raise AssertionError("Original record failed after recovery")
                status, _, html = read(record, Accept="text/html")
                if status != 200 or b"<html" not in html:
                    raise AssertionError("Numbered HTML record failed after recovery")
                for name in ("catalogue.sqlite.gz", "place-snapshot.zip"):
                    status, headers, body = read(prefix + "/downloads/" + name, Range="bytes=100-131")
                    file = folder / ("public-data" if name.startswith("place-") else "downloads") / name
                    with file.open("rb") as saved:
                        saved.seek(100)
                        if (status != 206 or body != saved.read(32)
                                or headers["Content-Range"] != f"bytes 100-131/{file.stat().st_size}"):
                            raise AssertionError("Invalid restored download byte range")
                audited.append({"number": edition["number"], "sample_id": example, "range_checks": 2})

            search = None
            if EDITION in state["editions"]:
                status, _, html = read("/version/1/de/search?q=Silbermann")
                if status != 200 or b"/version/1/de/id/s4164" not in html or b"Silbermann" not in html:
                    raise AssertionError("Recovered edition 1 search cannot locate Johann Heinrich Silbermann")
                search = "Johann Heinrich Silbermann"
            if key == EDITION:
                with redirect_stdout(StringIO()):
                    citations = check_citations(origin, key)
            print(json.dumps({"edition": key, "number": number, "original_ids": state["editions"][key]["original_ids"],
                              "citation_checks": citations["checks"], "search": search, "audited_editions": audited,
                              "outbound_network": "loopback only"}, indent=2))
        finally:
            httpd.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
