"""Build a small, edition-bound relationship topology from the public base data.

Each adjacency entry holds a 20-bit neighbor ordinal and two six-bit masks for
recorded subject-to-object assertions in either direction. Evidence and roles
stay in the public relationship rows. Two copies of a row do not create two links.
"""

import argparse
from array import array
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import Struct
import sys

from catalogue import FAMILIES, decoded, opened

FORMAT = "openMusiXplora-relationship-topology/1"
ARCHIVE = "relationship-topology.bin.gz"
RECEIPT = "relationship-topology.json"
MAGIC = b"MXPTOPO1"
HEADER = Struct("<8s24sIII")
NEIGHBOR_BITS = 20
TYPES = (
    "relationship",
    "contribution",
    "property_event_context",
    "catalogue_link",
    "source_redirect",
    "shared_media",
)
TYPE_FLAGS = {kind: 1 << bit for bit, kind in enumerate(TYPES)}


def little_endian(values):
    if values.itemsize != 4:
        raise RuntimeError("Topology requires 32-bit unsigned integers")
    if sys.byteorder != "little":
        values.byteswap()
    return values.tobytes()


def adjacency(database):
    with opened(database) as db:
        entities = list(db.execute("select id,type from entities order by id collate binary"))
        if len(entities) > 1 << NEIGHBOR_BITS:
            raise ValueError("Topology exceeds the capacity of its record ordinals")
        by_id = {row[0]: i for i, row in enumerate(entities)}
        pairs = {}
        for item in db.execute("select body from items where kind='relationships'"):
            row = decoded(item[0])
            branch = row.get("type")
            if branch not in TYPE_FLAGS:
                raise ValueError(f"Unknown published relationship type: {branch!r}")
            left = by_id.get(row["subject"].get("id"))
            right = by_id.get(row["object"].get("id"))
            if left is None or right is None or left == right:
                continue
            if left > right:
                left, right, shift = right, left, len(TYPES)
            else:
                shift = 0
            key = (left << NEIGHBOR_BITS) | right
            pairs[key] = pairs.get(key, 0) | (TYPE_FLAGS[branch] << shift)
    return entities, pairs


def encode(database, edition):
    entities, pairs = adjacency(database)
    records = len(entities)
    targets = [[] for _ in entities]
    mask = (1 << len(TYPES)) - 1
    target_mask = (1 << NEIGHBOR_BITS) - 1
    for key, kinds in pairs.items():
        left, right = key >> NEIGHBOR_BITS, key & target_mask
        outgoing, incoming = kinds & mask, kinds >> len(TYPES)
        targets[left].append(right | (kinds << NEIGHBOR_BITS))
        targets[right].append(left | ((incoming | (outgoing << len(TYPES))) << NEIGHBOR_BITS))
    ids = [row[0].encode("utf-8") for row in entities]
    if any(not value or b"\0" in value for value in ids):
        raise ValueError("Topology cannot represent empty IDs or IDs containing null bytes")
    dictionary = b"".join(value + b"\0" for value in ids)
    family_codes = bytes(FAMILIES.index(row[1]) for row in entities)
    offsets, arcs = array("I", [0]), array("I")
    for neighbors in targets:
        neighbors.sort(key=lambda arc: arc & target_mask)
        arcs.extend(neighbors)
        offsets.append(len(arcs))
    payload = b"".join((
        HEADER.pack(MAGIC, edition.encode("ascii"), records, len(dictionary), len(arcs)),
        dictionary, family_codes, little_endian(offsets), little_endian(arcs),
    ))
    return payload, records, len(pairs)


def build(database: Path, output: Path, edition: str) -> dict:
    """Write an immutable payload and return the descriptor used by both clients."""
    if not re.fullmatch(r"ed-[a-f0-9]{20}", edition):
        raise ValueError("Expected an immutable data-edition ID")
    binding = database.parent / "edition.json"
    if binding.is_file() and json.loads(binding.read_text(encoding="utf-8"))["id"] != edition:
        raise ValueError("The supplied database belongs to another edition")
    payload, records, pairs = encode(database, edition)
    compressed = gzip.compress(payload, compresslevel=6, mtime=0)
    with output.open("xb") as stream:
        stream.write(compressed)
    return {
        "format": FORMAT,
        "edition": edition,
        "path": output.name,
        "sha256": sha256(compressed).hexdigest(),
        "bytes": len(compressed),
        "records": records,
        "pairs": pairs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path, help="New directory for the payload and descriptor")
    parser.add_argument("--edition", required=True)
    arguments = parser.parse_args()
    arguments.output.mkdir(parents=True, exist_ok=True)
    descriptor = build(arguments.database, arguments.output / ARCHIVE, arguments.edition)
    with (arguments.output / RECEIPT).open("x", encoding="utf-8") as stream:
        json.dump(descriptor, stream, indent=2)
        stream.write("\n")
    print(json.dumps(descriptor))


if __name__ == "__main__":
    main()
