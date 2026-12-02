"""Commit a reviewed catalogue publication, change the default, or record an edition review.

The sole public commit point is published.json. It is replaced atomically after the
retained files and immutable edition descriptor are in place. Interrupted promotions
can be retried. Previously published numbers and file checksums never change.
"""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from edition_dates import public_dates, same_registration

if __package__:
    from .retain_edition import component_fingerprints, write_bindings
else:
    from retain_edition import component_fingerprints, write_bindings

ID = re.compile(r"ed-[0-9a-f]{20}")
BASELINE = {
    "de": "Erste Datenausgabe mit dem Leipziger Katalogexport, den separat am 13. Juli 2026 abgerufenen Ortsdaten und dem zweisprachigen Vokabular.",
    "en": "First data edition with the Leipzig catalogue export, the separately retrieved place data of 13 July 2026 and the bilingual vocabulary.",
}


def read(path):
    return json.loads(path.read_bytes())


def validate_id(key):
    if not isinstance(key, str) or not ID.fullmatch(key):
        raise ValueError("Invalid edition fingerprint")
    return key


def issue_date(value=None):
    value = value or datetime.now(timezone.utc).date().isoformat()
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Use a YYYY-MM-DD date")
    return value


def bilingual(note):
    if not isinstance(note, dict) or any(
        not isinstance(note.get(lang), str) or not note[lang].strip() for lang in ("de", "en")
    ):
        raise ValueError("Publication notes are required in German and English")
    return {lang: note[lang].strip() for lang in ("en", "de")}


def prepare(folder, reference):
    if __package__:
        from .scholarly import prepare_release
    else:
        from scholarly import prepare_release
    # The operator tool also runs on a host without the application modules.
    # Recheck the same three distribution inputs as Edition.read before committing.
    hashes = component_fingerprints(folder)
    material = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode("ascii")
    if folder.name != "ed-" + hashlib.sha256(material).hexdigest()[:20]:
        raise ValueError("Retained files disagree with the candidate fingerprint")
    return prepare_release(folder, reference)


def empty():
    return {"schema": 1, "current": None, "editions": {}, "component_aliases": {}, "reviews": []}


def indexes(state):
    return {str(entry["number"]): ident for ident, entry in state["editions"].items()}


def validate_state(archive, state):
    entries = state["editions"]
    numbers = indexes(state)
    if (state.get("schema") != 1 or len(numbers) != len(entries)
            or any(type(item["number"]) is not int or item["number"] < 1 for item in entries.values())
            or (entries and state["current"] not in entries)):
        raise ValueError("Invalid public edition register")
    packages = set()
    deposits = set()
    for ident, item in entries.items():
        path = archive / validate_id(ident)
        descriptor = read(path / "edition.json")
        if not same_registration(descriptor, {"id": ident, **item}):
            raise ValueError("A public edition has lost its original number, date, or directory")
        if binding := item.get("deposit"):
            if __package__:
                from .zenodo_binding import validate_binding
            else:
                from zenodo_binding import validate_binding
            validate_binding(binding)
            if binding["record_id"] in deposits:
                raise ValueError("A Zenodo version cannot identify two catalogue editions")
            deposits.add(binding["record_id"])
        for package in item["package_revisions"]:
            key = validate_id(package["id"])
            if key in entries or key in packages:
                raise ValueError("A package revision belongs to more than one publication")
            folder = archive / ".packages" / key
            if not (folder / "downloads/manifest.json").is_file() or not (folder / "public-data/place-snapshot-manifest.json").is_file():
                raise ValueError("Missing published package revision " + key)
            packages.add(key)
    if any(value not in entries for value in state["component_aliases"].values()):
        raise ValueError("Component alias has an unknown edition")
    # These backup indexes record numbers and source aliases issued by earlier software.
    # These may lag an interrupted commit that already wrote published.json.
    for name, expected in (("numbers.json", numbers), ("aliases.json", state["component_aliases"])):
        path = archive / name
        if path.exists():
            old = read(path)
            if not isinstance(old, dict) or any(k not in expected or expected[k] != v for k, v in old.items()):
                raise ValueError("Lost or rebound published identifiers in " + name)


def commit(archive, state):
    validate_state(archive, state)
    write_bindings(archive / "published.json", state)
    write_bindings(archive / "numbers.json", indexes(state))
    write_bindings(archive / "aliases.json", state["component_aliases"])
    fd = os.open(archive, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return state


@contextmanager
def locked(archive):
    archive = Path(archive)
    archive.mkdir(exist_ok=True, parents=True)
    with (archive / ".retain.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def bind_components(state, ident, path):
    base = read(path / "downloads" / "manifest.json")["release"]
    supplement = read(path / "public-data" / "place-snapshot-manifest.json")["version"]
    for key in (base, supplement):
        state["component_aliases"].setdefault(key, ident)
    return {"catalogue": base, "place_snapshot": supplement}


def bootstrap(archive, current, historical=(), *, note=None):
    """Import explicitly identified, previously public editions preserving their original numbers."""
    validate_id(current)
    keys = set(map(validate_id, [current, *historical]))
    with locked(archive):
        if (archive / "published.json").exists():
            state = read(archive / "published.json")
            validate_state(archive, state)
            if current != state["current"] or keys != set(state["editions"]):
                raise ValueError("Cannot reinitialize an existing public register")
            return state
        descriptors = [read(archive / key / "edition.json") for key in keys]
        state = empty()
        previous = None
        for desc in sorted(descriptors, key=lambda d: d["number"]):
            key = validate_id(desc["id"])
            if key not in keys:
                raise ValueError("Misnamed retained directory")
            folder = archive / key
            profile = prepare(folder, previous)
            state["editions"][key] = {
                "number": desc["number"], "issued": issue_date(public_dates(desc)["issued"]),
                "semantic_id": profile["semantic_id"], "original_ids": profile["original_ids"],
                "note": bilingual(note or (BASELINE if desc["number"] == 1 else {
                    "en": "Previously published catalogue edition.", "de": "Bereits veröffentlichte Datenausgabe."})),
                "package_revisions": [],
            }
            bind_components(state, key, folder)
            previous = folder
        legacy_aliases = archive / "aliases.json"
        if legacy_aliases.exists():
            for alias, owner in read(legacy_aliases).items():
                if owner not in keys or alias not in (
                        read(archive / owner / "downloads/manifest.json")["release"],
                        read(archive / owner / "public-data/place-snapshot-manifest.json")["version"]):
                    raise ValueError("Legacy alias has no matching issued component")
                state["component_aliases"][alias] = owner
        state["current"] = current
        return commit(archive, state)


def publish(archive, ident, note, *, issued=None):
    validate_id(ident)
    with locked(archive):
        journal = archive / "published.json"
        if not journal.exists() and ((archive / "numbers.json").exists() or (archive / "aliases.json").exists()):
            raise ValueError("Bootstrap the previous public register first")
        state = read(journal) if journal.exists() else empty()
        validate_state(archive, state)
        entries = state["editions"]
        if ident in entries or any(p["id"] == ident for item in entries.values() for p in item["package_revisions"]):
            # Repair secondary indexes on retry without undoing a subsequent select or promoting twice.
            return commit(archive, state)
        note = bilingual(note)
        packages = archive / ".packages"
        candidate = next((p for p in [archive / ".staged" / ident, archive / ident, packages / ident]
                          if p.is_dir()), None)
        if candidate is None:
            raise ValueError("No such verified candidate")
        receipt = read(candidate / "candidate.json")
        if receipt["id"] != ident:
            raise ValueError("Candidate receipt has the wrong fingerprint")
        when = issue_date(issued or receipt.get("issued"))
        previous = max(entries, key=lambda k: entries[k]["number"]) if entries else None
        try:
            profile = prepare(candidate, archive / previous if previous else None)
        except ValueError:
            # A byte-level revision of an older edition can predate IDs added in a
            # later edition. Only exact scholarly identity qualifies in this case.
            profile = prepare(candidate, None)
            if not any(item["semantic_id"] == profile["semantic_id"] for item in entries.values()):
                raise
        owner = next((key for key, item in entries.items() if item["semantic_id"] == profile["semantic_id"]), None)
        if owner:
            # Bytes from this package remain available without changing any earlier file URL.
            packages.mkdir(mode=0o755, exist_ok=True)
            packages.chmod(0o755)
            destination = packages / ident
            components = bind_components(state, owner, candidate)
            entries[owner]["package_revisions"].append({"id": ident, "issued": when, "note": note, **components})
        else:
            number = max((e["number"] for e in entries.values()), default=0) + 1
            destination = archive / ident
            write_bindings(candidate / "edition.json", {"id": ident, "number": number, "issued": when})
            entries[ident] = {"number": number, "issued": when, "semantic_id": profile["semantic_id"],
                              "original_ids": profile["original_ids"], "note": note, "package_revisions": []}
            bind_components(state, ident, candidate)
            state["current"] = ident
        if candidate != destination:
            if destination.exists():
                raise ValueError("Publication destination already exists")
            candidate.rename(destination)
        return commit(archive, state)


def select(archive, ident):
    """Select a published default. All historically published numbers remain resolvable."""
    with locked(archive):
        state = read(archive / "published.json")
        validate_state(archive, state)
        if ident not in state["editions"]:
            raise ValueError("Only a previously published edition may be selected")
        state["current"] = ident
        return commit(archive, state)


def review(archive, when, note):
    """Record an review with no changes without issuing a scholarly edition."""
    with locked(archive):
        state = read(archive / "published.json")
        validate_state(archive, state)
        row = {"date": issue_date(when), "edition": state["current"], "result": "unchanged", "note": bilingual(note)}
        for existing in state["reviews"]:
            if existing["date"] == row["date"]:
                if existing != row:
                    raise ValueError("A different review was already recorded for that date")
                return state
        state["reviews"].append(row)
        return commit(archive, state)


def bind_zenodo(archive, ident, record_id, version_doi, index_sha256):
    if __package__:
        from .zenodo_binding import verify
    else:
        from zenodo_binding import verify
    validate_id(ident)
    state = read(archive / "published.json")
    validate_state(archive, state)
    entry = state["editions"].get(ident)
    if entry is None:
        raise ValueError("A Zenodo version can be attached only to a published scholarly edition")
    previous = entry.get("deposit")
    if previous:
        if ((previous["record_id"], previous["version_doi"], previous["files"]["index"]["sha256"])
                != (record_id, version_doi, index_sha256)):
            raise ValueError("Cannot replace an existing Zenodo version binding")
        return state
    # Stream the published file before locking the register. Other editions can
    # still be selected or reviewed while the complete ZIP is being verified.
    result = verify(archive / ident, entry, record_id, version_doi, index_sha256)
    with locked(archive):
        state = read(archive / "published.json")
        validate_state(archive, state)
        entry = state["editions"][ident]
        if entry.setdefault("deposit", result) != result:
            raise ValueError("Cannot replace an existing Zenodo version binding")
        return commit(archive, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("bootstrap", "publish", "select", "review", "bind-zenodo"):
        p = commands.add_parser(name)
        p.add_argument("archive", type=Path)
        if name != "review":
            p.add_argument("edition")
        if name == "bind-zenodo":
            p.add_argument("--record-id", required=True)
            p.add_argument("--version-doi", required=True)
            p.add_argument("--index-sha256", required=True)
        if name == "bootstrap":
            p.add_argument("historical", nargs="*")
        if name in ("publish", "review", "bootstrap"):
            p.add_argument("--note-en", required=name != "bootstrap")
            p.add_argument("--note-de", required=name != "bootstrap")
        if name in ("publish", "review"):
            p.add_argument("--issued", required=name == "review")
    a = parser.parse_args()
    note = {"de": a.note_de, "en": a.note_en} if getattr(a, "note_en", None) or getattr(a, "note_de", None) else None
    if a.command == "bootstrap":
        result = bootstrap(a.archive, a.edition, a.historical, note=note)
    elif a.command == "publish":
        result = publish(a.archive, a.edition, note, issued=a.issued)
    elif a.command == "bind-zenodo":
        result = bind_zenodo(a.archive, a.edition, a.record_id, a.version_doi, a.index_sha256)
    elif a.command == "select":
        result = select(a.archive, a.edition)
    else:
        result = review(a.archive, a.issued, note)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
