"""Build direct static JSON and JSON-LD aliases for a complete verified API snapshot."""
import argparse
from contextlib import contextmanager
import gzip
import hashlib
from itertools import zip_longest
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import sys
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from graph_distributions import _ordered_records
from materialize_graph_files import _hash, _new_tree
from public_identifiers import public_id
from static_editions_reader import StaticEdition

NAMES = {"json": "record.json", "jsonld": "native.jsonld", "modon": "modon.jsonld", "cidoc-crm": "cidoc-crm.ttl"}
ALIASES = {"json": "json", "jsonld": "jsonld"}
FORMAT = "openMusiXplora/static-api-aliases/1"
INVENTORY = "alias-files.ndjson.gz"
FIELDS = {"url", "href", "next", "evidence", "citation", "self", "release", "html", "place_snapshot",
          "editorial_annotations", "listening_samples", "relationships", "identifiers", "statements", "ontology",
          "modon", "cidoc-crm", "attributed_to", "replacement", "source_url", "edition_description",
          "place_url", "concordance"}
KEY_FILES = re.compile(r"^entities/([0-9a-f]{2})/([0-9a-f]{64})/(record\.json|native\.jsonld|modon\.jsonld|cidoc-crm\.ttl)$")


class _Reader:
    """Incremental reader for the two large containers in the exported top-level JSON object."""
    def __init__(self, stream):
        self.stream = stream
        self.buf = ""
        self.pos = 0
        self.decoder = json.JSONDecoder()

    def fill(self):
        chunk = self.stream.read(128 * 1024)
        self.buf = self.buf[self.pos:] + chunk
        self.pos = 0
        return bool(chunk)

    def peek(self):
        while True:
            while self.pos < len(self.buf) and self.buf[self.pos] in " \r\n\t":
                self.pos += 1
            if self.pos < len(self.buf):
                return self.buf[self.pos]
            if not self.fill():
                return ""

    def take(self, char):
        if self.peek() != char:
            raise ValueError("Malformed API snapshot manifest")
        self.pos += 1

    def value(self):
        self.peek()
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buf, self.pos)
                self.pos = end
                return value
            except json.JSONDecodeError:
                if not self.fill():
                    raise ValueError("Truncated or invalid API snapshot JSON") from None

    def fields(self, opening, closing):
        self.take(opening)
        if self.peek() != closing:
            while True:
                yield
                if self.peek() == closing:
                    break
                self.take(",")
        self.take(closing)


def manifest_items(path, *, entities_only=False):
    with path.open(encoding="utf-8") as stream:
        reader = _Reader(stream)
        keys = set()
        for _ in reader.fields("{", "}"):
            key = reader.value()
            if key in keys:
                raise ValueError("Duplicate top-level snapshot field")
            keys.add(key)
            reader.take(":")
            if key == "entities":
                for _ in reader.fields("[", "]"):
                    yield "entity", None, reader.value()
                if entities_only:
                    return
            elif key == "files":
                for _ in reader.fields("{", "}"):
                    name = reader.value()
                    reader.take(":")
                    value = reader.value()
                    if not entities_only:
                        yield "file", name, value
            else:
                value = reader.value()
                if not entities_only:
                    yield "meta", key, value
        if reader.peek() or not {"entities", "files"}.issubset(keys):
            raise ValueError("Missing snapshot containers or extra bytes after manifest")


def snapshot_audit(path, edition, fingerprint, *, selection_limit=None):
    meta, selected, seen, expected = {}, [], {}, set()
    count = 0
    for group, name, value in manifest_items(path):
        if group == "meta":
            if name in meta:
                raise ValueError("Duplicate snapshot metadata key")
            meta[name] = value
        elif group == "entity":
            count += 1
            if selection_limit is not None and count > selection_limit:
                raise ValueError("Snapshot is too large for literal Apache rules. Qualify complete API aliases and graph files.")
            ident = value["id"]
            if not isinstance(ident, str) or not ident or "/" in ident or "\\" in ident or any(ord(c) < 32 for c in ident):
                raise ValueError("Original identifier cannot be served as one static path segment")
            key = hashlib.sha256(ident.encode()).hexdigest()
            if key in expected:
                raise ValueError("Duplicate entity in API snapshot")
            expected.add(key)
            for kind, basename in NAMES.items():
                if value[kind] != f"entities/{key[:2]}/{key}/{basename}":
                    raise ValueError("Inconsistent snapshot route for original ID")
            record = json.loads((path.parent / value["json"]).read_bytes())
            if record["id"] != ident or record["catalogue_edition"] != fingerprint:
                raise ValueError("Original ID or edition in API response disagrees with the snapshot")
            if selection_limit is not None:
                selected.append(value)
        else:
            if (not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_./-]*", name)
                    or any(s in ("", ".", "..") for s in name.split("/"))):
                raise ValueError("Unexpected path in API snapshot inventory")
            member = path.parent / name
            if not member.resolve().is_relative_to(path.parent.resolve()) or member.is_symlink():
                raise ValueError("API snapshot path leaves its directory")
            if value != {"bytes": member.stat().st_size, "sha256": _hash(member)}:
                raise ValueError("API snapshot file differs from its inventory: " + name)
            match = KEY_FILES.fullmatch(name)
            if match:
                prefix, key, basename = match.groups()
                bit = 1 << tuple(NAMES.values()).index(basename)
                if prefix != key[:2] or seen.get(key, 0) & bit:
                    raise ValueError("Invalid or duplicate entity representation in snapshot")
                seen[key] = seen.get(key, 0) | bit
    if (meta.get("format") != "openMusiXplora-static-api/1" or meta.get("edition") != edition
            or meta.get("fingerprint") != fingerprint):
        raise ValueError("API snapshot belongs to a different edition")
    if not count or seen.keys() != expected or any(mask != 15 for mask in seen.values()):
        raise ValueError("Incomplete machine representation inventory")
    return selected, _hash(path), count


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _rebase(value, source_dir, field="", in_links=False):
    if isinstance(value, dict):
        return {k: _rebase(v, source_dir, k, field == "links") for k, v in value.items()}
    if isinstance(value, list):
        return [_rebase(v, source_dir, field, in_links) for v in value]
    if not isinstance(value, str) or not value or field in (
            "id", "@id", "@context", "value", "label", "source_label", "source_text", "source_role"):
        return value
    # Localized catalogue API resources are JSON files. A literal such as an
    # edition token can also occur under "release" and must retain its spelling.
    generated_resource = value.startswith("../") and "/resources/" in value
    if not (in_links or field in FIELDS or generated_resource):
        return value
    if value.startswith(("/", "#")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
        return value
    url = urlsplit(value)
    if not url.path:
        return value
    if not in_links and not url.path.endswith((".json", ".jsonld", ".ttl", ".html")):
        return value
    target = posixpath.normpath(posixpath.join(source_dir, url.path))
    if target == ".." or target.startswith("../../"):
        raise ValueError("Relative API link points outside the numbered edition")
    return urlunsplit(("", "", posixpath.relpath(target, "by-id/json"), url.query, url.fragment))


def _record_bytes(snapshot, entry):
    profile = json.loads((snapshot.parent / entry["json"]).read_bytes())
    json_payload = json_bytes(_rebase(profile, posixpath.dirname(entry["json"])))
    native = (snapshot.parent / entry["jsonld"]).read_bytes()
    graph = json.loads(native)
    if graph.get("@id") != public_id(entry["id"]) or not isinstance(graph.get("@context"), dict):
        raise ValueError("Expected a self-contained native JSON-LD document for the original ID")
    return {"json": json_payload, "jsonld": native}


def aliases(source, snapshot, directory, pin, *, build=False, minimum_free_bytes=0):
    if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin) or minimum_free_bytes < 0:
        raise ValueError("Supply the independent Portable index SHA-256 and a nonnegative reserve")
    with StaticEdition(source, pin) as reader:
        edition = reader.index["edition"]
        _, snapshot_sha, count = snapshot_audit(snapshot, edition["number"], edition["id"])
        if count != reader.index["counts"]["records"]:
            raise ValueError("The API snapshot does not cover the complete Portable ID set")
        if directory.is_symlink():
            raise ValueError("A regular API alias directory is required")
        with _alias_stage(directory, build) as stage:
            for kind in ALIASES:
                if build:
                    (stage / kind).mkdir()
                if (stage / kind).is_symlink() or not (stage / kind).is_dir():
                    raise ValueError("Invalid representation directory")
            index = stage / INVENTORY
            exact_ids = set()
            mode = "wb" if build else "rb"
            with index.open("xb" if build else "rb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode=mode, mtime=0) as inventory:
                entries = (v for _, _, v in manifest_items(snapshot, entities_only=True))
                for record, entry in zip_longest(_ordered_records(reader), entries):
                    if record is None or entry is None or record["profile"]["id"] != entry["id"]:
                        raise ValueError("Snapshot must contain each pinned original ID exactly once in source order")
                    ident = entry["id"]
                    exact_ids.add(ident)
                    hashes = {}
                    for kind, payload in _record_bytes(snapshot, entry).items():
                        name = stage / kind / (ident + "." + ALIASES[kind])
                        if build:
                            if shutil.disk_usage(stage).free < minimum_free_bytes + len(payload) + 8192:
                                raise OSError("Building API aliases would consume the configured storage reserve")
                            try:
                                with name.open("xb") as member:
                                    member.write(payload)
                            except FileExistsError as exc:
                                raise ValueError("The volume cannot keep the original API filenames distinct: " + repr(ident)) from exc
                        sha = hashlib.sha256(payload).hexdigest()
                        if name.stat().st_size != len(payload) or _hash(name) != sha:
                            raise ValueError("API alias differs from the verified source representation")
                        hashes[kind] = {"bytes": len(payload), "sha256": sha}
                    row = {"id": ident, "files": hashes}
                    if build:
                        inventory.write(json_bytes(row))
                    elif json.loads(inventory.readline()) != row:
                        raise ValueError("API alias inventory differs from the verified file")
                if not build and inventory.read(1):
                    raise ValueError("Unexpected extra API aliases")
            for kind in ALIASES:
                with os.scandir(stage / kind) as members:
                    suffix = "." + ALIASES[kind]
                    actual = set()
                    for item in members:
                        if not item.name.endswith(suffix):
                            raise ValueError("Unexpected entry in the API alias directory")
                        actual.add(item.name[:-len(suffix)])
                if actual != exact_ids:
                    raise ValueError("Static API filenames differ from the exact original IDs")
            result = {"format": FORMAT, "coverage": "complete", "records": count, "edition": edition["number"],
                      "fingerprint": edition["id"], "indexSha256": pin, "apiSnapshotSha256": snapshot_sha,
                      "inventory": {"path": INVENTORY, "sha256": _hash(index)}, "pathInSnapshot": "by-id/"}
            status = stage / "coverage.json"
            if build:
                status.write_bytes(json_bytes(result))
            elif status.is_symlink() or json.loads(status.read_bytes()) != result:
                raise ValueError("API alias coverage receipt differs from the verified data")
            return result


@contextmanager
def _alias_stage(dest, build):
    if build:
        with _new_tree(dest) as stage:
            yield stage
    else:
        yield dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("build", "verify"))
    p.add_argument("source", type=Path)
    p.add_argument("snapshot", type=Path)
    p.add_argument("directory", type=Path, help="Tree to serve at by-id/ inside the static API snapshot")
    p.add_argument("--index-sha256", required=True)
    p.add_argument("--min-free-gib", type=int, default=0)
    args = p.parse_args()
    try:
        print(json.dumps(aliases(args.source, args.snapshot, args.directory, args.index_sha256,
                                 build=args.action == "build", minimum_free_bytes=args.min_free_gib*1024**3), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        p.exit(1, str(exc) + "\n")
