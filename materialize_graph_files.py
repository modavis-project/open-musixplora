"""Build or independently verify the complete direct-file RDF tree of a Portable edition."""
import argparse
from contextlib import contextmanager
import gzip
import hashlib
from itertools import zip_longest
import json
import os
import re
from pathlib import Path
import shutil
import tempfile

from graph_distributions import EXTENSIONS, file_url, record_file, record_inputs
from static_editions_reader import StaticEdition

MANIFEST = "graph-files.json"
INVENTORY = "graph-files.ndjson.gz"
FORMAT = "openMusiXplora/direct-graph-files/1"


def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _hash(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular graph-distribution file: " + str(path))
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _filename(identifier, kind):
    # The URL contains a percent-encoded ID. Ordinary static hosts decode it once.
    if not identifier or any(c in identifier for c in ("/", "\\", "\0")):
        raise ValueError("This original ID cannot be served as one static filename: " + repr(identifier))
    return identifier + "." + EXTENSIONS[kind]


def _metadata(source, pin):
    if not isinstance(pin, str) or not re.fullmatch(r"[a-f0-9]{64}", pin):
        raise ValueError("Verification requires the independently obtained edition index SHA-256")
    with StaticEdition(source, pin) as reader:
        return reader.index["edition"], reader.index["counts"]["records"]


def _manifest(edition, count, pin, inventory, totals, source):
    return {"format": FORMAT, "coverage": "complete", "records": count,
            "edition": {"number": edition["number"], "id": edition["id"]}, "indexSha256": pin,
            "inventory": {"path": INVENTORY, "sha256": _hash(inventory)},
            "editorialNotesSha256": _hash(source / "editorial-annotations.json"),
            "profiles": {kind: {"files": count, "bytes": totals[kind], "urlTemplate":
                                file_url(kind, "EXACT_ID", edition["number"]).replace("EXACT_ID", "{encodedId}")}
                         for kind in EXTENSIONS}}


def verify_files(source, directory, pin):
    """Match every native ID and both graph hashes, including the total file count."""
    edition, count = _metadata(source, pin)
    if directory.is_symlink() or any((directory / k).is_symlink() for k in EXTENSIONS):
        raise ValueError("Graph tree contains a symlink in place of a directory")
    totals = dict.fromkeys(EXTENSIONS, 0)
    with gzip.open(directory / INVENTORY, "rb") as stream:
        seen = 0
        records = record_inputs(source, index_sha256=pin)
        for inputs, line in zip_longest(records, stream):
            if inputs is None or line is None:
                raise ValueError("Graph inventory does not cover the source edition")
            record, notes = inputs
            identifier = record["profile"]["id"]
            entry = json.loads(line)
            if entry["id"] != identifier or set(entry["files"]) != set(EXTENSIONS):
                raise ValueError("Graph inventory is missing a record or a representation")
            for kind in EXTENSIONS:
                path = directory / kind / _filename(identifier, kind)
                size = path.stat().st_size
                checksum = _hash(path)
                if entry["files"][kind] != {"sha256": checksum, "bytes": size}:
                    raise ValueError("Graph file differs from its inventory: " + str(path))
                expected_bytes = record_file(kind, record, notes)
                if size != len(expected_bytes) or checksum != hashlib.sha256(expected_bytes).hexdigest():
                    raise ValueError("Graph differs from the projection of the verified source: " + str(path))
                del expected_bytes
                totals[kind] += size
            seen += 1
    if seen != count or any(sum(1 for _ in (directory / k).iterdir()) != count for k in EXTENSIONS):
        raise ValueError("File counts disagree with the pinned Portable edition")
    expected = _manifest(edition, count, pin, directory / INVENTORY, totals, source)
    manifest = directory / MANIFEST
    if manifest.is_symlink() or json.loads(manifest.read_bytes()) != expected:
        raise ValueError("Coverage manifest differs from the verified files or edition")
    return expected


@contextmanager
def _new_tree(dest):
    if not dest.parent.is_dir():
        raise ValueError("Create the output parent on the intended volume first")
    lock = dest.parent / ("." + dest.name + ".graph-build.lock")
    with lock.open("x"):
        try:
            if os.path.lexists(dest):
                raise FileExistsError(dest)
            with tempfile.TemporaryDirectory(prefix=".graph-build-", dir=dest.parent) as temporary:
                stage = Path(temporary) / "data"
                stage.mkdir()
                yield stage
                if os.path.lexists(dest):
                    raise FileExistsError(dest)
                stage.rename(dest)
        finally:
            lock.unlink(missing_ok=True)


def build_files(source, dest, pin, *, minimum_free_bytes=0):
    if minimum_free_bytes < 0:
        raise ValueError("The free-space reserve must be nonnegative")
    edition, count = _metadata(source, pin)
    with _new_tree(dest) as stage:
        for kind in EXTENSIONS:
            (stage / kind).mkdir()
        totals = dict.fromkeys(EXTENSIONS, 0)
        with (stage / INVENTORY).open("xb") as raw, gzip.GzipFile(
            fileobj=raw, mode="wb", filename="", mtime=0) as inventory:
            for record, notes in record_inputs(source, index_sha256=pin):
                identifier = record["profile"]["id"]
                files = {}
                for kind in EXTENSIONS:
                    path = stage / kind / _filename(identifier, kind)
                    payload = record_file(kind, record, notes)
                    if shutil.disk_usage(stage).free < minimum_free_bytes + len(payload) + 8192:
                        raise OSError("Selected volume would fall below its free-space reserve")
                    try:
                        with path.open("xb") as stream:
                            stream.write(payload)
                    except FileExistsError as exc:
                        raise ValueError("The volume cannot keep these original filenames distinct: "
                                         + repr(identifier)) from exc
                    files[kind] = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
                    totals[kind] += len(payload)
                    del payload
                inventory.write(_json({"id": identifier, "files": files}))
        summary = _manifest(edition, count, pin, stage / INVENTORY, totals, source)
        (stage / MANIFEST).write_bytes(_json(summary))
        verify_files(source, stage, pin)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "verify"))
    parser.add_argument("edition_directory", type=Path)
    parser.add_argument("data_directory", type=Path, help="A new staging data directory for build, existing for verify")
    parser.add_argument("--index-sha256", required=True, help="Independently recorded Portable index digest")
    parser.add_argument("--min-free-gib", type=int, default=0, help="Free space to preserve on the chosen output volume")
    args = parser.parse_args()
    try:
        if args.action == "build":
            result = build_files(args.edition_directory, args.data_directory, args.index_sha256,
                                 minimum_free_bytes=args.min_free_gib * 1024**3)
        else:
            result = verify_files(args.edition_directory, args.data_directory, args.index_sha256)
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, str(exc) + "\n")
