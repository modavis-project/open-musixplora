"""Compare every personal/general catalogue link with its archived subject, object and direction."""

import argparse
import json
import sqlite3
import zlib
from pathlib import Path


def read_table(source, table):
    data = json.loads(
        (source / f"mim_table_{table}.json").read_text().lstrip("\ufeff ,\t\r\n")
    )
    return data if isinstance(data, list) else data["data"]


def check(catalogue, source):
    db = sqlite3.connect(
        catalogue.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
    )
    try:
        expected = {}
        for name, category, subject, obj in [
            ("beziehung", "Catalogue relationship", "F41X", "F41Y"),
            ("relation", "Catalogue association", "maior", "minor"),
        ]:
            token = db.execute(
                "select token from evidence_catalogue where category=?", (category,)
            ).fetchone()[0]
            pairs = [(r.get(subject), r.get(obj)) for r in read_table(source, name)]
            expected[token] = (pairs, bytearray(len(pairs)))
        n = 0
        for owner, body in db.execute(
            "select entity_id,body from items where kind='relationships'"
        ):
            edge = json.loads(zlib.decompress(body))
            tokens = [
                ref.rsplit("/", 1)[-1].split("-") for ref in edge.get("evidence", [])
            ]
            rows = [(t, int(i)) for t, i in tokens if t in expected]
            if not rows:
                continue
            if len(rows) != 1:
                raise AssertionError(
                    "Multiple source rows on a single relationship assertion"
                )
            token, row = rows[0]
            entries, seen = expected[token]
            left, right = entries[row]
            if (
                not left
                or not right
                or edge["subject"]["id"] != left
                or edge["object"]["id"] != right
            ):
                raise AssertionError("Source relationship endpoint mismatch")
            flag = (1 if owner == left else 0) | (2 if owner == right else 0)
            if (
                flag == 0
                or seen[row] & flag
                or edge["direction"] != {1: "outgoing", 2: "incoming", 3: "self"}[flag]
            ):
                raise AssertionError("Duplicate occurrence or incorrect direction")
            seen[row] |= flag
            n += 1
        source_rows = 0
        complete = 0
        for pairs, seen in expected.values():
            source_rows += len(pairs)
            for (a, b), flag in zip(pairs, seen, strict=True):
                if (a and b and flag != 3) or (not (a and b) and flag):
                    raise AssertionError("Missing source endpoint occurrence")
                complete += bool(a and b)
        return {
            "relationship_source_rows": source_rows,
            "rows_with_both_endpoints": complete,
            "verified_public_endpoint_occurrences": n,
            "all_original_subjects_objects_and_directions": True,
        }
    finally:
        db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("catalogue", type=Path)
    p.add_argument("source", type=Path)
    o = p.parse_args()
    print(json.dumps(check(o.catalogue, o.source)))
