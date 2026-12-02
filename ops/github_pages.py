"""Prepare and rehearse the Portable publication tree locally."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ops.check_codeberg_pages import check_delivery, measure
from ops.package_static_pages import package
from ops.qualify_static_site import qualify
import navigator_links
from static_editions_reader import StaticEdition
from edition_dates import public_dates

SITE_LIMIT = 1_000_000_000  # GitHub Pages published site size.
FILE_LIMIT = 100 * (1 << 20)  # Standard Git object limit.
FILE_WARNING = 50 * (1 << 20)
PROJECT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}")


def check(site, edition_id, pin, *, navigator_revision=None):
    """Check the public file tree and bind it to an independently recorded edition."""
    report = measure(site, SITE_LIMIT)
    if not (site / ".nojekyll").is_file():
        raise ValueError("Missing .nojekyll at the publishing root")
    if report["largest_file_bytes"] > FILE_LIMIT:
        raise ValueError(f"File exceeds GitHub's 100 MiB limit: {report['largest_file']}")
    if report["edition_id"] != edition_id:
        raise ValueError("Portable site has a different edition fingerprint")
    if report["preview"] is not False:
        raise ValueError("Rebuild with --published for the GitHub Pages candidate")
    version = site / "version" / str(report["edition"])
    config = json.loads((version / "site.json").read_bytes())
    if config["native"]["mode"] not in ("blocks", "zenodo"):
        raise ValueError("Use the self-contained compact site as the publishing root")
    if config["indexSha256"] != pin:
        raise ValueError("The site and independently obtained index pin differ")
    with StaticEdition(version, pin) as reader:
        if config["edition"] != {**reader.index["edition"], **public_dates(reader.index["edition"])}:
            raise ValueError("The verified index describes a different edition")
        report["records"] = reader.index["counts"]["records"]
        report["evidence"] = reader.index["counts"]["evidence"]
    binding = config.get("navigatorLinks")
    if navigator_revision is not None and (not binding or binding.get("version") != navigator_revision):
        raise ValueError("The site does not contain the expected Navigator supplement")
    if binding:
        navigator_links.verify_portable(version, binding, edition_id, pin)
    for path in site.rglob("*"):
        relative = path.relative_to(site)
        if (path.is_symlink() or (not path.is_file() and not path.is_dir())
                or any(part.startswith(".") and relative.as_posix() not in (".nojekyll", ".gitattributes")
                       for part in relative.parts)):
            raise ValueError(f"Unexpected publication path: {relative}")
    return {**report, "index_sha256": pin, "headroom_bytes": SITE_LIMIT - report["site_bytes"],
            "git_large_file_warning": report["largest_file_bytes"] > FILE_WARNING}


class ProjectFiles(SimpleHTTPRequestHandler):
    """Loopback rehearsal of a project prefix, static files and a custom 404."""

    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".jsonld": "application/ld+json", ".ttl": "text/turtle",
                      ".deflate": "application/octet-stream"}

    def __init__(self, *args, site, prefix, **kwargs):
        self.prefix = prefix
        self.site = site.resolve()
        super().__init__(*args, directory=str(self.site), **kwargs)

    def send_head(self):
        path = urlsplit(self.path).path
        if self.prefix != "/" and path in ("/", self.prefix.rstrip("/")):
            self.send_response(302)
            self.send_header("Location", self.prefix)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        if not path.startswith(self.prefix):
            super().send_error(404)
            return None
        target = self.project_file(self.path)
        if not target.resolve().is_relative_to(self.site) or (target.is_dir() and any(
            not (target / name).resolve().is_relative_to(self.site) for name in ("index.html", "index.htm")
        )):
            self.send_error(404)
            return None
        return super().send_head()

    def project_file(self, path):
        if path.startswith(self.prefix):
            path = "/" + path[len(self.prefix):]
        return Path(super().translate_path(path))

    def translate_path(self, path):
        return str(self.project_file(path))

    def list_directory(self, path):
        self.send_error(404)
        return None

    def send_error(self, code, message=None, explain=None):
        if code != 404:
            return super().send_error(code, message, explain)
        payload = (self.site / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)


def serve(site, project, port):
    if project and not PROJECT.fullmatch(project):
        raise ValueError("Supply a GitHub repository name without slashes")
    if not (site / "index.html").is_file() or not (site / "404.html").is_file():
        raise ValueError("Select the generated Portable site root")
    prefix = f"/{project}/" if project else "/"
    handler = partial(ProjectFiles, site=site, prefix=prefix)
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"http://127.0.0.1:{server.server_port}{prefix}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "package"):
        command = actions.add_parser(action)
        command.add_argument("site", type=Path)
        command.add_argument("--edition-id", required=True)
        command.add_argument("--index-sha256", required=True)
        command.add_argument("--navigator-revision", help="Require a specific Navigator supplement revision")
        if action == "package":
            command.add_argument("output", type=Path, help="New ZIP outside the publication tree")
            command.add_argument("--scratch", type=Path, help="Working storage for a complete archive verification (default: output parent)")
        else:
            command.add_argument("--base-url", help="Optional hosted project URL, ending in /")
            command.add_argument("--record", default="4013925")
            command.add_argument("--evidence", help="An optional source-reference identifier to verify over HTTP")
    preview = actions.add_parser("serve")
    preview.add_argument("site", type=Path)
    preview.add_argument("--project", default="open-musixplora", help="Use an empty value to rehearse the origin root")
    preview.add_argument("--port", type=int, default=5522)
    args = parser.parse_args()
    try:
        if args.action == "serve":
            return serve(args.site, args.project, args.port)
        report = check(args.site, args.edition_id, args.index_sha256, navigator_revision=args.navigator_revision)
        number = report["edition"]
        if args.action == "package":
            if args.output.exists():
                raise ValueError("Choose a new package filename")
            verification = qualify(args.site, number, args.index_sha256, args.scratch or args.output.parent)
            report.update(qualification=verification, package=package(args.site, args.output))
        elif args.base_url:
            report["delivery"] = check_delivery(args.site, args.base_url, number, args.index_sha256,
                                                args.record, check_404=True)
            if args.evidence:
                directory = f"version/{number}/"
                with (StaticEdition(args.site / directory, args.index_sha256) as local,
                      StaticEdition(args.base_url + directory, args.index_sha256) as hosted):
                    if hosted.get_bytes(args.evidence, "evidence") != local.get_bytes(args.evidence, "evidence"):
                        raise ValueError("Served source reference differs from the checked edition")
                report["delivery"]["verified_evidence"] = args.evidence
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
