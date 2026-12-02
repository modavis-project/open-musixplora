"""Serve the self-contained static showcase on loopback, including ordinary HTTP byte ranges."""
import argparse
import errno
import hashlib
import json
from functools import partial
from http.client import HTTPConnection, HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import sys
from threading import Timer
import webbrowser


class StaticFiles(SimpleHTTPRequestHandler):
    """Read static files only. A ranged response never reads beyond its requested end."""
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".jsonld": "application/ld+json", ".ttl": "text/turtle"}
    range_remaining = None

    def __init__(self, *args, entry=None, **kwargs):
        self.entry = entry
        super().__init__(*args, **kwargs)

    def send_head(self):
        self.range_remaining = None
        if self.entry == "portable" and self.path.split("?", 1)[0] == "/":
            self.send_response(302)
            self.send_header("Location", f"/{self.entry}/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        root = Path(self.directory).resolve()
        requested = Path(self.translate_path(self.path)).resolve()
        if not requested.is_relative_to(root):
            self.send_error(404, "File not found")
            return None
        if requested.is_dir():
            for name in ("index.html", "index.htm"):
                if not (requested / name).resolve().is_relative_to(root):
                    self.send_error(404, "File not found")
                    return None
        value = self.headers.get("Range")
        if not value or not requested.is_file():
            return super().send_head()
        size = requested.stat().st_size
        modified = self.date_time_string(requested.stat().st_mtime)
        if self.headers.get("If-Range", modified) != modified:
            return super().send_head()
        match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", value)
        if match is None or not any(match.groups()):
            # Unsupported multi-range requests are served as normal full responses.
            return super().send_head()
        begin, finish = match.groups()
        if begin:
            start = int(begin)
            end = min(int(finish), size - 1) if finish else size - 1
        else:
            start = max(0, size - int(finish))
            end = size - 1
        if start > end or start >= size:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        source = requested.open("rb")
        try:
            source.seek(start)
            self.range_remaining = end - start + 1
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(str(requested)))
            self.send_header("Content-Length", str(self.range_remaining))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Last-Modified", modified)
            self.end_headers()
            return source
        except BaseException:
            source.close()
            raise

    def copyfile(self, source, outputfile):
        if self.range_remaining is None:
            return super().copyfile(source, outputfile)
        remaining = self.range_remaining
        while remaining:
            block = source.read(min(remaining, 65536))
            if not block:
                break
            outputfile.write(block)
            remaining -= len(block)


def showcase_identity(root, entry="catalogue"):
    registry_path = f"{entry}/editions.json"
    registry_bytes = (root / registry_path).read_bytes()
    registry = json.loads(registry_bytes)
    current = registry.get("current")
    if registry.get("format") != "openMusiXplora-static-editions/1" or type(current) is not int or current < 1:
        raise ValueError("Invalid local openMusiXplora edition register")
    registered = next((row for row in registry["editions"] if row["number"] == current), None)
    config_path = f"{entry}/version/{current}/site.json"
    config_bytes = (root / config_path).read_bytes()
    site = json.loads(config_bytes)
    edition = site.get("edition", {})
    if (registered is None or edition.get("number") != current or edition.get("id") != registered.get("id")
            or not re.fullmatch(r"[a-f0-9]{64}", site.get("indexSha256", ""))):
        raise ValueError("Local site and edition register disagree")
    return {registry_path: registry_bytes, config_path: config_bytes}


def matches_showcase(port, identity):
    # Direct loopback connections only. Never follow a redirect or a system proxy.
    for path, expected in identity.items():
        conn = HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", "/" + path, headers={"Accept-Encoding": "identity"})
            response = conn.getresponse()
            if response.status != 200 or response.read(len(expected) + 1) != expected:
                return False
        except (OSError, HTTPException):
            return False
        finally:
            conn.close()
    return True


def reusable_server(root, preferred, port_file, entry="catalogue"):
    """Return (server to run, port) or (None, port of the matching running edition)."""
    from fcntl import flock, LOCK_EX

    identity = showcase_identity(root, entry)
    handler = partial(StaticFiles, directory=str(root), entry=entry)
    with port_file.open("a+", encoding="ascii") as state:
        flock(state, LOCK_EX)
        state.seek(0)
        value = state.read(8).strip()
        saved = int(value) if re.fullmatch(r"[0-9]{1,5}", value) else 0
        for port in dict.fromkeys((preferred, saved)):
            if 0 < port <= 65535 and matches_showcase(port, identity):
                return None, port
        try:
            server = ThreadingHTTPServer(("127.0.0.1", preferred), handler)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        try:
            state.seek(0)
            state.truncate()
            state.write(str(server.server_port))
        except BaseException:
            server.server_close()
            raise
    return server, server.server_port


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Showcase directory containing catalogue/index.html")
    parser.add_argument("--entry", choices=("catalogue", "portable"), default="catalogue",
                        help="Directory of the site relative to the showcase root")
    parser.add_argument("--port", type=int, default=5493, help="Loopback port; 0 selects an available port")
    parser.add_argument("--open", action="store_true", help="Open the catalogue in the default web browser")
    parser.add_argument("--reuse", action="store_true", help="Reopen the matching local showcase or select an available port (macOS/Unix)")
    args = parser.parse_args()
    root = args.directory.resolve()
    if not (root / args.entry / "index.html").is_file():
        parser.error(f"Choose the showcase directory containing {args.entry}/index.html")
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 to 65535")
    if args.reuse:
        cache_key = root if args.entry == "catalogue" else root / args.entry
        root_hash = hashlib.sha256(str(cache_key).encode()).hexdigest()[:24]
        cache = Path.home() / ("Library/Caches" if sys.platform == "darwin" else ".cache") / "openMusiXplora"
        port_file = cache / f"{root_hash}.port"
        try:
            cache.mkdir(parents=True, exist_ok=True, mode=0o700)
            server, port = reusable_server(root, args.port, port_file, args.entry)
        except (OSError, ValueError, KeyError, ImportError) as error:
            parser.exit(1, f"{error}\n")
    else:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(StaticFiles, directory=str(root), entry=args.entry))
        port = server.server_port
    url = f"http://127.0.0.1:{port}/{args.entry}/"
    print(url, flush=True)
    if args.open:
        Timer(0, webbrowser.open, (url,)).start()
    if server is not None:
        with server:
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
