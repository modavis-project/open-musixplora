"""List and retrieve the exact files of openMusiXplora Data Edition 1."""
import argparse
from contextlib import closing
from functools import lru_cache, partial
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from urllib.error import HTTPError

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ops import zenodo_binding as zenodo

ROOT = Path(__file__).resolve().parents[1]
INVENTORY_FILE = ROOT / "edition" / "1" / "files.json"
INVENTORY_NAME = "EDITION-1-FILES.json"
HDM_NAME = "ro-crate-metadata.json"
HDM_FILE = INVENTORY_FILE.with_name(HDM_NAME)
PINS_FILE = INVENTORY_FILE.with_name("descriptor-pins.json")
PINS = json.loads(PINS_FILE.read_bytes())
INVENTORY_SHA256 = PINS[INVENTORY_NAME]
HDM_SHA256 = PINS[HDM_NAME]
RECORD_ID = "24567547"
VERSION_DOI = "10.5281/zenodo.24567547"
CHUNK = 1 << 20


def inventory():
    """Return the files covered by the release inventory, keyed by deposit filename."""
    raw = INVENTORY_FILE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INVENTORY_SHA256:
        raise ValueError("The bundled release inventory has changed")
    doc = json.loads(raw)
    if (str(doc["record_id"]) != RECORD_ID or doc["version_doi"] != VERSION_DOI
            or doc["format"] != "openMusiXplora-edition-deposition/2"
            or doc.get("excluded_from_inventory") != [INVENTORY_NAME, HDM_NAME]):
        raise ValueError("Unexpected release inventory")
    entries = doc["source_edition_files"] + doc["navigator_and_portable_files"] + doc["preservation_files"]
    rows = {}
    for row in entries:
        name = zenodo.file_name(row["filename"])
        if (name in rows or name in PINS or type(row["bytes"]) is not int
                or row["bytes"] <= 0 or not re.fullmatch(r"md5:[a-f0-9]{32}", row["checksum"])
                or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])):
            raise ValueError(f"Invalid release inventory entry for {name}")
        rows[name] = row
    return rows


def entry(name):
    rows = inventory()
    if name in PINS:
        path = INVENTORY_FILE if name == INVENTORY_NAME else HDM_FILE
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != PINS[name]:
            raise ValueError(f"The bundled descriptor has changed: {name}")
        return {"filename": name, "bytes": len(data), "sha256": PINS[name]}
    if name not in rows:
        raise ValueError(f"Unknown Edition 1 filename: {name}")
    return rows[name]


@lru_cache(maxsize=1)
def check_public():
    """Accept the published version only when its anonymous inventory matches this checkout."""
    try:
        zenodo.version_metadata(RECORD_ID, VERSION_DOI)
        for name in (INVENTORY_NAME, HDM_NAME):
            row = entry(name)
            raw = zenodo.small(zenodo.content_url(RECORD_ID, name), row["bytes"])
            if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(f"Zenodo's release inventory differs from this checkout at {name}")
    except HTTPError as exc:
        if exc.code in (401, 403, 404):
            exc.close()
            raise ValueError(f"Edition 1 is not publicly available at Zenodo (HTTP {exc.code}). "
                             "Use --from-dir with the reviewed local files.") from exc
        raise
    return True


def verify_file(path, row):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size != row["bytes"]:
        raise ValueError(f"Missing file or incorrect size: {path}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
            raise ValueError(f"SHA-256 mismatch: {path}")
    return path


def draft_file(name):
    # The CLI's authenticated reader disables redirects. Credentials stay on the Zenodo API.
    from openmxp_cli.archives import open_zenodo_file
    return open_zenodo_file(RECORD_ID, name, draft=True)


@lru_cache(maxsize=1)
def check_draft():
    for name in (INVENTORY_NAME, HDM_NAME):
        row = entry(name)
        with draft_file(name) as stream:
            raw = stream.read(row["bytes"] + 1)
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(f"The owner's draft inventory differs from this release at {name}")


def fetch(name, output_dir, from_dir=None, *, draft=False):
    """Reuse a verified cache file or atomically stage a checked copy."""
    if draft and from_dir is not None:
        raise ValueError("Choose either local release files or the owner's Zenodo draft")
    row = entry(name)
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    if target.exists() or target.is_symlink():
        return verify_file(target, row)

    if draft:
        check_draft()
        open_stream = partial(draft_file, name)
    elif from_dir is None:
        check_public()
        open_stream = partial(zenodo.get, zenodo.content_url(RECORD_ID, name))
    else:
        source = Path(from_dir) / name
        if not source.is_file() or source.is_symlink():
            raise ValueError(f"Missing local release file: {source}")
        open_stream = partial(source.open, "rb")

    def transfer():
        temporary = None
        try:
            with closing(open_stream()) as stream, tempfile.NamedTemporaryFile(dir=directory, prefix=".openmxp-", delete=False) as out:
                temporary = Path(out.name)
                total = 0
                digest = hashlib.sha256()
                while chunk := stream.read(CHUNK):
                    total += len(chunk)
                    if total > row["bytes"]:
                        raise ValueError(f"{name} exceeds its recorded length")
                    digest.update(chunk)
                    out.write(chunk)
                if total < row["bytes"]:
                    raise zenodo.ShortRead(f"{name} differs from its recorded length or SHA-256")
                if digest.hexdigest() != row["sha256"]:
                    raise ValueError(f"{name} differs from its recorded length or SHA-256")
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, target)
            return target
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    return zenodo.retry_read(transfer) if from_dir is None else transfer()


def cache_inputs(mode, directory, draft=False):
    """Cache only the distributions used by the requested installer; safe to resume."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    release = json.loads(INVENTORY_FILE.read_bytes())
    rows = inventory()
    revision = release["navigator_link_revision"]
    if mode == "portable":
        names = [name for name in rows if name.startswith("openMusiXplora-Portable-GitHub-Pages-")]
        if len(names) != 1:
            raise ValueError("Expected one complete Portable ZIP in this edition")
    elif mode == "server":
        manifest = fetch("manifest.json", directory, draft=draft)
        base = [row["name"] for row in json.loads(manifest.read_bytes())["files"]]
        names = ["manifest.json", "SHA256SUMS", *base, "edition.json", "vocabulary-data.json",
                 "place-snapshot.json", "place-snapshot-manifest.json", "place-snapshot.zip",
                 f"navigator-supplement-{revision}.json", revision + ".json.gz"]
    else:
        raise ValueError(f"Unknown installation type: {mode}")
    needed = sum(rows[n]["bytes"] for n in names if not (directory / n).exists())
    if needed > shutil.disk_usage(directory).free:
        raise OSError(f"At least {needed:,} free bytes are required for the missing inputs")
    for name in names:
        print(fetch(name, directory, draft=draft), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list the deposit filenames")
    commands.add_parser("check-public", help="verify the anonymous published record and release inventory")
    show = commands.add_parser("describe", help="show the planned public URL, size and digest for a file")
    show.add_argument("filename")
    get = commands.add_parser("get", help="stage a verified file from Zenodo or a local deposit mirror")
    get.add_argument("filename")
    get.add_argument("--output-dir", type=Path, required=True)
    source = get.add_mutually_exclusive_group()
    source.add_argument("--from-dir", type=Path, help="directory with the original Zenodo filenames")
    source.add_argument("--draft", action="store_true", help="owner-only authenticated read using ZENODO_API_KEY")
    cache = commands.add_parser("cache-inputs", help="download the exact inputs required by one installer")
    cache.add_argument("mode", choices=("portable", "server"))
    cache.add_argument("--output-dir", type=Path, required=True)
    cache.add_argument("--draft", action="store_true", help="owner-only authenticated read using ZENODO_API_KEY")
    args = parser.parse_args()
    try:
        if args.command == "list":
            print("\n".join(sorted([*inventory(), *PINS])))
        elif args.command == "describe":
            row = entry(args.filename)
            print(json.dumps({**row, "version_doi": VERSION_DOI,
                              "public_url": zenodo.content_url(RECORD_ID, args.filename)}, indent=2))
        elif args.command == "check-public":
            check_public()
            print(f"Verified published Edition 1: {VERSION_DOI}")
        elif args.command == "cache-inputs":
            cache_inputs(args.mode, args.output_dir, args.draft)
        else:
            print(fetch(args.filename, args.output_dir, args.from_dir, draft=args.draft))
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
