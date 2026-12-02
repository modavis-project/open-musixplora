"""Build a portable record archive from the verified inputs of one registered edition."""
import argparse
from dataclasses import replace
from datetime import date
import gzip
from heapq import merge
import json
from pathlib import Path
import shutil
import tempfile
import zipfile

from catalogue import Catalogue, opened
from editions import Edition, pin_json, selected
from release_stream import digest as sha256
from portable_records import FORMAT, MAX_MEMBER, digest
import snapshot_access as places

BLOCK_SIZE = 1 << 20


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


def member(archive, name, data):
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=4)
    if info.flag_bits & 8:
        raise ValueError("A seekable ZIP output is required")
    return {"member": name, "offset": archive.fp.tell() - info.compress_size,
            "compressed_bytes": info.compress_size, "bytes": len(data), "sha256": digest(data)}


def write_blocks(archive, kind, records, target_size=BLOCK_SIZE):
    blocks = []
    payload = bytearray()
    first = previous = None
    count = 0

    def flush():
        name = f"{kind}/{len(blocks):06d}.jsonl"
        blocks.append({**member(archive, name, payload), "first": first, "last": previous, "count": count})
        payload.clear()

    for key, line in records:
        if not isinstance(key, str) or (previous is not None and key <= previous):
            raise ValueError(f"Duplicate or unsorted {kind} identifier {key!r}")
        if len(line) > MAX_MEMBER or not line.endswith(b"\n"):
            raise ValueError(f"Invalid or oversized {kind} row {key!r}")
        if count and len(payload) + len(line) > target_size:
            flush()
            count = 0
        if not count:
            first = key
        payload.extend(line)
        previous = key
        count += 1
    if count:
        flush()
    return blocks


def entity_rows(cat, downloads, concordance, edition):
    historic = places.snapshot()
    place_ids = historic["places"]
    memberships = places.member_index()[0]
    hierarchies = places.hierarchy_index()
    extra = places.extra_index(cat)
    pending_links = set(concordance["records"])

    def base():
        with gzip.open(downloads / "catalogue.jsonl.gz", "rb") as file:
            for line in file:
                entity = json.loads(line)
                yield entity["profile"]["id"], entity

    def supplemental():
        for ident in sorted(extra):
            doc = places.record(cat, ident, historic["version"])
            yield ident, {"profile": doc, **places.reference_collections(ident)}

    for ident, entity in merge(base(), supplemental(), key=lambda pair: pair[0]):
        profile = entity["profile"]
        relationships = entity.get("relationships", ())
        for section in ("places", "facts"):
            if section in profile:
                profile[section] = places.link_references(
                    cat, ident, profile[section], relationships=relationships
                )
        if "statements" in entity:
            entity["statements"] = places.link_references(
                cat, ident, entity["statements"], relationships=relationships
            )
        if ident in pending_links:
            pending_links.remove(ident)
            entity["external_concordance"] = {"version": concordance["version"], "items": concordance["records"][ident]}
        if ident in place_ids or ident in memberships or ident in hierarchies:
            supplement = {"version": historic["version"]}
            if ident in place_ids:
                supplement["place"] = place_ids[ident]
            if ident in memberships:
                supplement["attestations"] = places.attestations(ident)
            if ident in hierarchies:
                supplement["hierarchy_appearances"] = hierarchies[ident]
            entity["place_snapshot"] = supplement
        entity["edition"] = {"number": edition.number, "fingerprint": edition.id}
        yield ident, json_bytes(pin_json(entity, edition.selector))
    if pending_links:
        raise ValueError("Unmatched original IDs in the external concordance")


def evidence_rows(downloads):
    with gzip.open(downloads / "evidence.jsonl.gz", "rb") as file:
        for line in file:
            yield json.loads(line)["evidence_id"], line


def registered_edition(root):
    from edition_dates import same_registration, public_dates

    edition = Edition.read(root)
    registered = json.loads((root / "edition.json").read_bytes())
    if (registered.get("id") != edition.id or type(registered.get("number")) is not int
            or registered["number"] < 1 or not isinstance(registered.get("issued"), str)
            or date.fromisoformat(registered["issued"]).isoformat() != registered["issued"]):
        raise ValueError("Edition registration does not match the verified source")
    authority = root.parent / "published.json"
    if authority.exists():
        published = json.loads(authority.read_bytes())["editions"].get(edition.id, {})
        if not published or not same_registration(registered, {"id": edition.id, **published}):
            raise ValueError("The data edition disagrees with the publication register")
    numbers = root.parent / "numbers.json"
    if numbers.exists() and json.loads(numbers.read_bytes()).get(str(registered["number"])) != edition.id:
        raise ValueError("The edition number is bound to another fingerprint")
    return replace(edition, number=registered["number"], issued=public_dates(registered)["issued"])


def add_readers(folder, archive_url=None):
    from portable_viewer import render
    shutil.copyfile(Path(__file__).with_name("portable_records.py"), folder / "portable_records.py")
    (folder / "record.html").write_text(render(sha256(folder / "index.json"), archive_url=archive_url), encoding="utf-8")
    names = ["index.json", "portable_records.py", "record.html", "records.zip"]
    checksums = [f"{sha256(folder / name)}  {name}\n" for name in names]
    (folder / "portable-SHA256SUMS").write_text("".join(checksums), encoding="ascii")


def build(root, destination, *, archive_url=None):
    root = Path(root).resolve()
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    if destination.is_relative_to(root):
        raise ValueError("Choose an output directory outside the sealed edition")
    edition = registered_edition(root)
    downloads = root / "downloads"
    manifest = json.loads((downloads / "manifest.json").read_bytes())
    source_files = {row["name"]: row for row in manifest["files"]}
    metadata_files = {name: downloads / name for name in
                      ("dataset.json", "vocabulary.json", "external-concordance.json", "README.txt")}
    for name in (*metadata_files, "catalogue.jsonl.gz", "evidence.jsonl.gz"):
        file = downloads / name
        if file.stat().st_size != source_files[name]["bytes"] or sha256(file) != source_files[name]["sha256"]:
            raise ValueError("Source distribution failed verification: " + name)
    metadata_files.update({"catalogue-manifest.json": downloads / "manifest.json",
                           "edition-vocabulary.json": edition.vocabulary,
                           "place-snapshot.json": edition.public_data / "place-snapshot.json",
                           "place-snapshot-manifest.json": edition.public_data / "place-snapshot-manifest.json"})
    dataset = json.loads(metadata_files["dataset.json"].read_bytes())
    concordance = json.loads(metadata_files["external-concordance.json"].read_bytes())
    cat = Catalogue(root)
    if cat.release != edition.base or dataset["version"] != edition.base:
        raise ValueError("Different base editions")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".portable-", dir=destination.parent) as stage, selected(edition):
        folder = Path(stage) / "package"
        folder.mkdir()
        with opened(cat.db) as db:
            distinct_locators = db.execute("SELECT count(*) FROM evidence_records").fetchone()[0]
        counts = {"base_entities": dataset["counts"]["entities"], "snapshot_only_entities": len(places.extra_index(cat)),
                  "base_evidence_references": dataset["counts"]["evidence"], "evidence": distinct_locators}
        counts["records"] = counts["base_entities"] + counts["snapshot_only_entities"]
        archive_path = folder / "records.zip"
        with zipfile.ZipFile(archive_path, "w", allowZip64=True) as archive:
            blocks = {}
            for kind, stream in (("records", entity_rows(cat, downloads, concordance, edition)),
                                 ("evidence", evidence_rows(downloads))):
                blocks[kind] = write_blocks(archive, kind, stream)
                if sum(row["count"] for row in blocks[kind]) != counts[kind]:
                    raise ValueError(f"Incomplete {kind} collection")
                print(f"{kind}: {counts[kind]:,} entries in {len(blocks[kind]):,} members", flush=True)
            metadata = {name: member(archive, "metadata/" + name, path.read_bytes())
                        for name, path in sorted(metadata_files.items())}
        index = {"format": FORMAT, "edition": {"id": edition.id, "number": edition.number, "issued": edition.issued,
                 "source_fingerprints": edition.fingerprints, "catalogue": edition.base, "place_snapshot": edition.supplement,
                 "external_concordance": concordance["version"]}, "counts": counts,
                 "archive": {"name": archive_path.name, "bytes": archive_path.stat().st_size, "sha256": sha256(archive_path)},
                 "compression": "zip-deflate", "blocks": blocks, "metadata": metadata}
        (folder / "index.json").write_bytes(json_bytes(index))
        add_readers(folder, archive_url)
        folder.rename(destination)
        print(f"Built {destination} ({index['archive']['bytes']:,} archive bytes)", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--archive-url", help="Immutable HTTPS ZIP file to use from the included browser viewer")
    args = parser.parse_args()
    build(args.edition, args.destination, archive_url=args.archive_url)
