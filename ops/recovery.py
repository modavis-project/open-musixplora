"""Capture edition bindings or rebuild a fresh serving directory from independent offline assets."""
import argparse
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from discovery import build
from editions import Edition
from ops.prepare_zenodo import verified_entries
from ops.publication import indexes, read, validate_id, validate_state
from ops.retain_edition import write_bindings
from ops.scholarly import prepare_release


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def metadata(path):
    return {"bytes": path.stat().st_size, "sha256": digest(path)}


def package_locations(state):
    for ident, entry in state["editions"].items():
        yield validate_id(ident), Path(ident), ident
        for revision in entry["package_revisions"]:
            key = validate_id(revision["id"])
            yield key, Path(".packages") / key, ident


def capture(archive):
    state = read(archive / "published.json")
    validate_state(archive, state)
    packages = {}
    for key, relative, owner in package_locations(state):
        root = archive / relative
        package = Edition.read(root)
        if package.id != key:
            raise ValueError("Package fingerprint differs from register: " + key)
        downloads = root / "downloads"
        _, base_files = verified_entries(downloads / "manifest.json", checksum_list=downloads / "SHA256SUMS")
        _, place_files = verified_entries(root / "public-data" / "place-snapshot-manifest.json")
        files = {}
        for folder, verified in (("downloads", base_files), ("public-data", place_files)):
            for asset in verified:
                name = asset["filename"]
                if name in files:
                    raise ValueError("Ambiguous recovery asset " + name)
                files[name] = {"directory": folder, "bytes": asset["bytes"], "sha256": asset["sha256"]}
        packages[key] = {"files": files, "database": metadata(root / "catalogue.sqlite"),
                         "vocabulary": metadata(root / "vocabulary-data.json"),
                         "estimated_index_bytes": (root / "discovery.sqlite").stat().st_size}
    if state != read(archive / "published.json"):
        raise ValueError("Publication register changed while capturing the recovery inventory")
    return {"schema": 1, "register": state, "packages": packages}


def verify(path, expected):
    if metadata(path) != {k: expected[k] for k in ("bytes", "sha256")}:
        raise ValueError("Recovery checksum or length differs: " + path.name)


def restore_package(source, root, key, inventory, edition):
    root.mkdir(parents=True)
    for name, entry in inventory["files"].items():
        if not name or Path(name).name != name or entry["directory"] not in ("downloads", "public-data"):
            raise ValueError("Invalid recovery filename or directory")
        original = source / name
        if original.is_symlink() or not original.is_file():
            raise ValueError("Recovery asset is missing: " + name)
        dest = root / entry["directory"] / name
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(original, dest)
        verify(dest, entry)
    downloads = root / "downloads"
    vocab = root / "vocabulary-data.json"
    if (source / vocab.name).is_file():
        shutil.copyfile(source / vocab.name, vocab)
    else:
        with zipfile.ZipFile(downloads / "static-mirror-kit.zip") as kit:
            with kit.open(vocab.name) as src, vocab.open("xb") as dest:
                shutil.copyfileobj(src, dest)
    verify(vocab, inventory["vocabulary"])
    with gzip.open(downloads / "catalogue.sqlite.gz", "rb") as src, (root / "catalogue.sqlite").open("xb") as dest:
        shutil.copyfileobj(src, dest, 1 << 20)
    verify(root / "catalogue.sqlite", inventory["database"])
    if Edition.read(root).id != key:
        raise ValueError("Recovered files identify a different edition")
    build(root)
    with closing(sqlite3.connect((root / "discovery.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as index:
        if index.execute("pragma quick_check").fetchone()[0] != "ok":
            raise ValueError("Recovered search index failed integrity verification")
    scholarly = prepare_release(root)
    if any(scholarly[field] != edition[field] for field in ("semantic_id", "original_ids")):
        raise ValueError("Recovered catalogue content differs from the recorded edition")


def restore(inventory, assets, destination):
    if inventory.get("schema") != 1 or destination.exists():
        raise ValueError("Use a supported recovery inventory and a new destination")
    state = inventory["register"]
    locations = list(package_locations(state))
    if {k for k, _, _ in locations} != set(inventory["packages"]):
        raise ValueError("Recovery inventory omits or adds a package")
    required = sum(p["database"]["bytes"] + p["vocabulary"]["bytes"] + 2 * p["estimated_index_bytes"]
                   + sum(f["bytes"] for f in p["files"].values())
                   for p in inventory["packages"].values())
    if shutil.disk_usage(destination.parent).free <= required:
        raise OSError("Insufficient recovery workspace for the catalogues and distribution files")
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".restoring-") as temp:
        archive = Path(temp) / "editions"
        for key, relative, owner in locations:
            source = assets / key
            if not source.is_dir() and len(locations) == 1:
                source = assets
            root = archive / relative
            entry = state["editions"][owner]
            restore_package(source, root, key, inventory["packages"][key], entry)
            if key == owner:
                write_bindings(root / "edition.json", {"id": key, "number": entry["number"], "issued": entry["issued"]})
        write_bindings(archive / "numbers.json", indexes(state))
        write_bindings(archive / "aliases.json", state["component_aliases"])
        validate_state(archive, state)
        write_bindings(archive / "published.json", state)
        if destination.exists():
            raise FileExistsError(destination)
        archive.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    c = commands.add_parser("capture")
    c.add_argument("archive", type=Path)
    r = commands.add_parser("restore")
    r.add_argument("inventory", type=Path)
    r.add_argument("assets", type=Path)
    r.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "capture":
        print(json.dumps(capture(args.archive), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        restore(read(args.inventory), args.assets, args.destination)
        print("Restored and verified", args.destination)
