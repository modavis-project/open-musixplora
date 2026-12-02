"""Measure a Portable build and check its delivery from a static HTTP origin."""
import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from static_editions_reader import StaticEdition
from static_routes import FORMAT


JAVASCRIPT = {"text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript"}
ENTRY_POINTS = ("index.html", "record.html", "resolve.html", "404.html", "editions.json", "routes.mjs")


def measure(site, maximum=None):
    """Measure logical bytes, regardless of how the local filesystem stores the files."""
    if any(not (site / name).is_file() for name in ENTRY_POINTS):
        raise ValueError("Expected the root of an assembled Portable site")
    register = json.loads((site / "editions.json").read_bytes())
    current = register.get("current") if isinstance(register, dict) else None
    if type(current) is not int or current < 1 or register.get("format") != FORMAT:
        raise ValueError("Invalid static edition register")
    version = site / "version" / str(current)
    settings = json.loads((version / "site.json").read_bytes())
    if settings["edition"]["number"] != current or not any(
        item["number"] == current and item["id"] == settings["edition"]["id"] and "projectPath" not in item
        for item in register["editions"]
    ):
        raise ValueError("The current edition must be present in this site")
    total = count = largest_size = 0
    largest_file = None
    for path in sorted(site.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Unexpected symbolic link in Portable output: {path.relative_to(site)}")
        if path.is_file():
            size = path.stat().st_size
            total += size
            count += 1
            if size > largest_size:
                largest_size = size
                largest_file = path.relative_to(site).as_posix()
    if maximum is not None and total > maximum:
        raise ValueError(f"Site uses {total:,} bytes before HTTP compression, above the specified {maximum:,}-byte limit")
    return {
        "edition": current,
        "edition_id": settings["edition"]["id"],
        "preview": settings["preview"],
        "site_bytes": total,
        "files": count,
        "largest_file": largest_file,
        "largest_file_bytes": largest_size,
        "confirmed_site_limit_bytes": maximum,
    }


def check_response(url, expected, mime, status=200):
    request = Request(url, headers={"Accept-Encoding": "identity"})
    try:
        response = urlopen(request, timeout=30)
    except HTTPError as exc:
        response = exc
    with response:
        if response.geturl() != url or response.status != status:
            raise ValueError(f"Expected direct HTTP {status} for {url}")
        if response.headers.get_content_type() not in mime:
            raise ValueError(f"Incorrect content type for {url}: {response.headers.get('Content-Type')}")
        if response.read(len(expected) + 1) != expected:
            raise ValueError(f"Served content differs from the local build: {url}")


def check_delivery(site, base, number, pin, record, check_404=False):
    parts = urlsplit(base)
    if (not parts.hostname or parts.username is not None or parts.password is not None
            or parts.query or parts.fragment or not parts.path.endswith("/")
            or (parts.scheme != "https" and not (
                parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")
            ))):
        raise ValueError("Supply an HTTPS site URL ending in /, or a loopback HTTP preview URL")
    version = f"version/{number}/"
    for name, types in (
        ("index.html", {"text/html"}),
        ("editions.json", {"application/json"}),
        ("routes.mjs", JAVASCRIPT),
        (version + "index.html", {"text/html"}),
        (version + "record.html", {"text/html"}),
        (version + "site.json", {"application/json"}),
        (version + "discovery/index.json", {"application/json"}),
        (version + "catalogue.mjs", JAVASCRIPT),
        (version + "record-site.mjs", JAVASCRIPT),
        (version + "native-record-links.js", JAVASCRIPT),
    ):
        check_response(base + name, (site / name).read_bytes(), types)
    record_url = base + version + "record.html?" + urlencode({"lang": "en", "id": record})
    check_response(record_url, (site / version / "record.html").read_bytes(), {"text/html"})
    with StaticEdition(site / version, pin) as local, StaticEdition(base + version, pin) as published:
        if published.get_bytes(record) != local.get_bytes(record):
            raise ValueError("Served catalogue record differs from the checked edition")
    if check_404:
        check_response(
            base + "__openmusixplora_delivery_check_missing__",
            (site / "404.html").read_bytes(),
            {"text/html"},
            status=404,
        )
    return {"base": base, "record_url": record_url, "verified_record": record, "checked_host_404": check_404}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="Local, extracted Portable directory")
    parser.add_argument("--max-site-bytes", type=int, help="Explicit limit confirmed for the chosen host")
    parser.add_argument("--base-url", help="Codeberg site or loopback preview URL, including the project subpath")
    parser.add_argument("--index-sha256", help="Independently verified index digest for HTTP checks")
    parser.add_argument("--record", help="Original ID used for the byte comparison")
    parser.add_argument("--check-404", action="store_true", help="Check that the host serves the Portable error document with HTTP 404")
    args = parser.parse_args()
    if (args.max_site_bytes is not None and args.max_site_bytes < 1
            or args.base_url and (not args.index_sha256 or not args.record)
            or args.check_404 and not args.base_url):
        parser.error("Use a positive site limit. HTTP checks require --base-url, --index-sha256 and --record.")
    try:
        report = measure(args.site, args.max_site_bytes)
        if args.base_url:
            report["delivery"] = check_delivery(
                args.site, args.base_url, report["edition"], args.index_sha256, args.record, args.check_404
            )
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
