"""Identify the research content of a candidate and require continuity of its original IDs.

The public number belongs to catalogue statements, source evidence, vocabulary,
concordance and provenance. ZIP headers, SQLite pages, compression settings and
download metadata have separate byte checksums. Version this algorithm explicitly.
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import zlib


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def database(root):
    path = (Path(root) / "catalogue.sqlite").resolve(strict=True)
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


def data(path, generated=()):
    document = json.loads(path.read_bytes())
    if isinstance(document, dict):
        for field in generated:
            document.pop(field, None)
    return document


def original_ids(root):
    root = Path(root)
    with closing(database(root)) as db:
        identifiers = {r[0] for r in db.execute("SELECT id FROM entities")}
    snapshot = data(root / "public-data" / "place-snapshot.json")
    for place in snapshot["places"].values():
        for group in place["role_groups"]:
            for member in group["members"]:
                if member["catalogue_status"] == "unresolved":
                    identifiers.add(member["id"])
    return identifiers


def _hash_rows(digest, db, table, columns, ordering, compressed=False):
    digest.update(canonical(table) + b"\n")
    for row in db.execute(f"SELECT {columns} FROM {table} ORDER BY {ordering}"):
        if compressed:
            row = [*row[:-1], json.loads(zlib.decompress(row[-1]))]
        digest.update(canonical(row) + b"\n")


def content_id(root):
    root = Path(root)
    digest = hashlib.sha256(b"openMusiXplora scholarly content v1\n")
    with closing(database(root)) as db:
        for table, columns, ordering, compressed in (
            ("entities", "id,type,label,status,profile", "id", True),
            ("items", "entity_id,kind,seq,body", "entity_id,kind,seq", True),
            ("evidence_catalogue", "token,category,source_sha256,row_count", "token", False),
            ("evidence_records", "id,row_sha256", "id", False),
            ("vocabulary", "id,scheme,code,body", "id", True),
            ("authority", "entity_id,scheme,value", "entity_id,scheme,value", False),
            ("term_usage", "entity_id,kind,term", "entity_id,kind,term COLLATE BINARY", False),
            ("entity_names", "entity_id,name", "entity_id,name COLLATE BINARY", False),
        ):
            _hash_rows(digest, db, table, columns, ordering, compressed)
        if db.execute("select 1 from sqlite_master where type='table' and name='editorial_evidence'").fetchone():
            _hash_rows(digest, db, "editorial_evidence", "id,citation,parent_release,proposal", "id")
        # The retained source snapshot and interpretation of evidence are meaningful even
        # when a release changes only its source attribution.
        meta = dict(db.execute("SELECT key,value FROM meta WHERE key IN ('source_snapshot','evidence_row_numbering')"))
        digest.update(canonical(meta) + b"\n")
    documents = (
        ("vocabulary", root / "vocabulary-data.json", ()),
        ("places", root / "public-data" / "place-snapshot.json", ("version", "catalogue_release")),
        ("dataset", root / "downloads" / "dataset.json", ("version", "vocabulary_hash")),
        ("concordance", root / "downloads" / "external-concordance.json", ("version",)),
    )
    for role, path, generated in documents:
        # A minimal release may legitimately have no supplementary concordance or dataset file.
        value = data(path, generated) if path.is_file() else None
        if role == "vocabulary" and isinstance(value, list):
            value.sort(key=lambda concept: concept["id"])
        digest.update(canonical([role, value]) + b"\n")
    return "sc1-" + digest.hexdigest()


def prepare_release(candidate_root, reference_root=None):
    identifiers = original_ids(candidate_root)
    if reference_root is not None:
        absent = original_ids(reference_root) - identifiers
        if absent:
            examples = ", ".join(repr(ident) for ident in sorted(absent)[:8])
            raise ValueError(f"Missing {len(absent)} previously issued original IDs, including {examples}. "
                             "Retain the records or prepare explicit historical notices.")
    return {"semantic_id": content_id(candidate_root), "original_ids": len(identifiers)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare_release(args.candidate, args.previous), sort_keys=True))
