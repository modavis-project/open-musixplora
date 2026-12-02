"""Verify published data against the frozen source/index, without writing either."""

import argparse
import hashlib
import json
import sqlite3
import zlib
from collections import Counter
from pathlib import Path

from release_fields import PRIVATE_PATH


def decode(row):
    return json.loads(zlib.decompress(row))


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def audit(target, index, source):
    db = read_only(target)
    archive = read_only(index)
    checks = {}

    def check(name, ok):
        checks[name] = bool(ok)
        if not ok:
            raise ValueError("Audit failed: " + name)

    try:
        check(
            "public_database_integrity",
            db.execute("pragma quick_check").fetchone()[0] == "ok",
        )
        check(
            "all_exact_source_ids",
            all(
                a == b
                for a, b in zip(
                    db.execute("select id,status from entities order by id"),
                    archive.execute(
                        "select entity_id,case has_master when 1 then 'master' else 'reference_only' end from entity order by entity_id"
                    ),
                    strict=True,
                )
            ),
        )
        check(
            "public_metadata_counts",
            int(db.execute("select value from meta where key='entities'").fetchone()[0])
            == db.execute("select count(*) from entities").fetchone()[0],
        )

        check(
            "all_profile_identifiers_exact",
            all(
                identifier == decode(body).get("id")
                for identifier, body in db.execute("select id,profile from entities")
            ),
        )

        def records(name):
            f = archive.execute(
                "select file_id,name from source_file where table_name=?", (name,)
            ).fetchone()
            with (source / f[1]).open("rb") as stream:
                for n, start, width in archive.execute(
                    "select row_number,start,length from raw_row where file_id=? order by row_number",
                    (f[0],),
                ):
                    stream.seek(start)
                    yield n, json.loads(stream.read(width))

        expected = Counter(
            (r["F41"], r["F34"], r.get("F34A", ""))
            for _, r in records("berufhis")
            if r.get("F34")
        )
        released = Counter()
        for identifier, blob in db.execute(
            "select entity_id,body from items where kind='statements' and entity_id in (select entity_id from term_usage where kind='historical_occupation_or_title')"
        ):
            s = decode(blob)
            if s.get("type") == "historical_occupation_or_title":
                released[(identifier, s.get("value"), s.get("position", ""))] += 1
        check("all_historical_occurrences_and_positions", expected == released)
        # Check every authoritative pair including duplicate entries from the two retained concordances.
        concordance = set()
        for table in ("konkordanz", "konkordanzBMLO"):
            for _, r in records(table):
                if (
                    r.get("F41")
                    and r.get("Referenz")
                    and r.get("F45")
                    and not PRIVATE_PATH.search(r["F45"])
                ):
                    concordance.add((r["F41"], r["Referenz"], r["F45"]))
        actual = set(db.execute("select entity_id,scheme,value from authority"))
        check("all_public_authority_pairs", actual == concordance)
        for table, cat in [
            ("relation", "Catalogue association"),
            ("beziehung", "Catalogue relationship"),
        ]:
            count = sum(1 for _ in records(table))
            token = db.execute(
                "select token from evidence_catalogue where category=?", (cat,)
            ).fetchone()[0]
            n = db.execute(
                "select count(*) from evidence_records where id>=? and id<?",
                (token + "-", token + "."),
            ).fetchone()[0]
            check("source_evidence_" + table, count == n)
        check(
            "english_and_original_concept_search",
            all(
                db.execute(
                    "select 1 from term_usage where entity_id='a0003' and term=? collate nocase",
                    (term,),
                ).fetchone()
                for term in ("composer", "Komponist", "Concert-Meister")
            ),
        )
        check(
            "all_vocabulary_searchable",
            db.execute("select count(*) from vocabulary").fetchone()[0]
            == int(
                db.execute("select value from meta where key='concepts'").fetchone()[0]
            ),
        )
        supplied = {row[0] for row in archive.execute("select sha256 from source_file")}
        check(
            "full_source_digests_in_evidence",
            all(
                sha in supplied
                for (sha,) in db.execute("select source_sha256 from evidence_catalogue")
            ),
        )
        token, sha = db.execute(
            "select token,source_sha256 from evidence_catalogue where category='Historical designation'"
        ).fetchone()
        idx, filename = archive.execute(
            "select file_id,name from source_file where sha256=?", (sha,)
        ).fetchone()
        row, start, width = archive.execute(
            "select row_number,start,length from raw_row where file_id=? order by row_number limit 1",
            (idx,),
        ).fetchone()
        with (source / filename).open("rb") as f:
            f.seek(start)
            digest = hashlib.sha256(f.read(width)).hexdigest()
        check(
            "original_row_digest",
            db.execute(
                "select row_sha256 from evidence_records where id=?",
                (token + "-" + str(row),),
            ).fetchone()
            == (digest,),
        )
        for entity, assertions in {
            "1002679": {"coordinates", "place_type"},
            "3030119": {"organization_activity"},
            "7009162": {"recording", "sound"},
            "5001131": {"bibliographic_record"},
        }.items():
            items = [
                decode(r[0])
                for r in db.execute(
                    "select body from items where entity_id=? and kind='statements'",
                    (entity,),
                )
            ]
            check(
                "field_coverage_" + entity, assertions <= {r.get("type") for r in items}
            )
        print(
            json.dumps(
                {
                    "checks": checks,
                    "counts": dict(
                        db.execute(
                            "select key,value from meta where key in ('entities','master','reference_only','evidence','statements','relationships','identifiers','concepts','concepts_with_english','release')"
                        )
                    ),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
    finally:
        db.close()
        archive.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("target", "index", "source"):
        p.add_argument("--" + name, type=Path, required=True)
    o = p.parse_args()
    audit(o.target, o.index, o.source)
