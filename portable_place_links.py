"""Reproduce the server's place links from a pinned, self-contained Portable edition."""

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import tempfile

from catalogue import index_master_place_names
from editions import pin_json
from snapshot_access import link_references, place_query
from static_editions_reader import StaticEdition


FORMAT = "openMusiXplora-portable-place-links/1"
MAX_SHARD_BYTES = 4 << 20


def records(reader):
    """Check record identities and order as well as each block's length and checksum."""
    for block in reader.index["blocks"]["records"]:
        count, previous = 0, None
        for line in reader.member(block).splitlines():
            record = json.loads(line)
            identifier = record["profile"]["id"]
            if ((count == 0 and identifier != block["first"])
                    or previous is not None and identifier <= previous):
                raise ValueError("Portable record order differs from its index")
            yield record
            previous = identifier
            count += 1
        if count != block["count"] or previous != block["last"]:
            raise ValueError("Portable record block differs from its declared range or count")


def bindings_for_record(record, place_index, edition):
    """Deduplicate identical requests shared by the profile, its facts and the statements."""
    profile = record["profile"]
    queries = {}
    for section in (profile.get("places", ()), profile.get("facts", ()), record.get("statements", ())):
        for row in section:
            query = place_query(row)
            if query is not None:
                queries.setdefault(query, row)
    linked = link_references(None, profile["id"], queries.values(),
                             relationships=record.get("relationships", ()), place_index=place_index,
                             place_attestations=record.get("place_snapshot", {}).get("attestations", ()))
    result = []
    for key, row in zip(queries, linked, strict=True):
        if ref := row.get("place"):
            if not isinstance(key[1], str) or ref["binding"] not in {"source_attested", "catalogue_relationship", "exact_name"}:
                raise ValueError("Unsupported place role or binding in record " + profile["id"])
            result.append([*key, pin_json(ref, edition)])
    return result


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def write_portable_place_links(version_directory, index_sha256):
    """Stage small JSON shards beside immutable edition files; return their per-file digests."""
    if not isinstance(index_sha256, str) or len(index_sha256) != 64:
        raise ValueError("A pinned record index SHA-256 is required")
    version = Path(version_directory)
    with StaticEdition(version, index_sha256) as reader:
        # Use the same master-only domain as the SQL query, including all duplicated labels.
        place_index = index_master_place_names(
            (p["id"], p["label"]) for record in records(reader) for p in (record["profile"],)
            if p["type"] == "Place" and p["record_status"] == "master"
        )
        edition = str(reader.index["edition"]["number"])
        counts = {"records": reader.index["counts"]["records"], "master_places": len(place_index[0]),
                  "linked_records": 0, "distinct_bindings": 0, "by_binding": Counter()}
        shards = {}
        with tempfile.TemporaryDirectory(dir=version.parent) as temp:
            staging = Path(temp) / "place-links"
            staging.mkdir()
            buffers = defaultdict(bytearray)
            sizes = Counter()
            for record in records(reader):
                identifier = record["profile"]["id"]
                rows = bindings_for_record(record, place_index, edition)
                if not rows:
                    continue
                counts["linked_records"] += 1
                counts["distinct_bindings"] += len(rows)
                counts["by_binding"].update(row[3]["binding"] for row in rows)
                key = hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:2]
                chunk = (b"," if sizes[key] else b"{") + json_bytes(identifier) + b":" + json_bytes(rows)
                sizes[key] += len(chunk)
                if sizes[key] + 2 > MAX_SHARD_BYTES:
                    raise ValueError("Portable place-link shard exceeds the reader's size bound")
                buffer = buffers[key]
                buffer.extend(chunk)
                if len(buffer) >= 32768:
                    with (staging / (key + ".json")).open("ab") as target:
                        target.write(buffer)
                    buffer.clear()
            for key, buffer in sorted(buffers.items()):
                path = staging / (key + ".json")
                with path.open("ab") as target:
                    target.write(buffer)
                    target.write(b"}\n")
                data = path.read_bytes()
                shards[path.stem] = {"path": "place-links/" + path.name, "bytes": len(data),
                                     "sha256": hashlib.sha256(data).hexdigest()}
            destination = version / "place-links"
            if destination.exists():
                if (set(f.name for f in destination.iterdir()) != set(f.name for f in staging.iterdir())
                        or any((destination / f.name).read_bytes() != f.read_bytes() for f in staging.iterdir())):
                    raise ValueError("Existing place-link files differ from the derived edition")
            else:
                staging.rename(destination)
    return {"format": FORMAT, "source_index_sha256": index_sha256, "shards": shards, "counts": counts}
