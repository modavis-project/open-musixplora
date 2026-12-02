"""Build the searchable labels, authorities and historical wording for one release."""

from base64 import b64encode
from contextlib import closing
from hashlib import sha256
from itertools import groupby, zip_longest
import argparse
import json
import re
import os
import sqlite3
from pathlib import Path
import zlib
from catalogue import PRESENCE_BITS, PRESENCE_FILE, PRESENCE_FORMAT, decoded, folded, opened


def stream(db, sql):
    for key, group in groupby(db.execute(sql), key=lambda r: r[0]):
        yield key, [tuple(r)[1:] for r in group]


def build(root):
    target = root / "discovery.sqlite"
    temp = target.with_suffix(".building")
    temp.unlink(missing_ok=True)
    with (
        opened(root / "catalogue.sqlite") as source,
        closing(sqlite3.connect(temp)) as out,
        out,
    ):
        out.executescript("""
        pragma journal_mode=off; pragma synchronous=off; pragma temp_store=memory;
        create table cards(n integer primary key, id text unique not null,type text,label text,status text);
        create table membership(concept text,n integer,primary key(concept,n)) without rowid;
        create table historical(literal text,n integer,primary key(literal,n)) without rowid;
        create table exact(key text,n integer,primary key(key,n)) without rowid;
        create table version(key text primary key,value text) without rowid;
        create virtual table ft using fts5(names,terms,history,identifiers,content='',tokenize='unicode61 remove_diacritics 2');
        """)
        version = source.execute(
            "select value from meta where key='release'"
        ).fetchone()[0]
        out.execute("insert into version values('release',?)", (version,))
        datasets = [
            stream(source, sql)
            for sql in (
                "select entity_id,name from entity_names order by entity_id",
                "select entity_id,kind,term from term_usage order by entity_id",
                "select entity_id,scheme,value from authority order by entity_id",
            )
        ]
        current = [next(s, None) for s in datasets]
        for n, (identifier, typ, label, status) in enumerate(
            source.execute("select id,type,label,status from entities order by id"), 1
        ):
            fields = []
            for i, s in enumerate(datasets):
                while current[i] is not None and current[i][0] < identifier:
                    current[i] = next(s, None)
                if current[i] is not None and current[i][0] == identifier:
                    fields.append(current[i][1])
                    current[i] = next(s, None)
                else:
                    fields.append([])
            names, terms, auth = fields
            history = [
                v
                for k, v in terms
                if k
                in (
                    "historical",
                    "historical_occupation_or_title",
                    "F34",
                    "historical_title",
                )
            ]
            concepts = [
                v
                for k, v in terms
                if k
                not in (
                    "historical",
                    "historical_occupation_or_title",
                    "F34",
                    "historical_title",
                )
            ]
            out.executemany(
                "insert or ignore into membership values(?,?)",
                ((v, n) for v in concepts if v.startswith("/vocab/")),
            )
            out.executemany(
                "insert or ignore into historical values(?,?)",
                ((v, n) for v in history),
            )
            concepts = [v for v in concepts if not v.startswith("/vocab/")]
            authorities = set(
                [identifier] + [v for _, v in auth] + [f"{s}:{v}" for s, v in auth]
            )
            out.execute(
                "insert into cards values(?,?,?,?,?)",
                (n, identifier, typ, label, status),
            )
            out.executemany(
                "insert or ignore into exact values(?,?)",
                ((folded(v), n) for v in authorities if v),
            )

            def joined(vals):
                return " ".join(dict.fromkeys(folded(v) for v in vals if v))

            out.execute(
                "insert into ft(rowid,names,terms,history,identifiers) values(?,?,?,?,?)",
                (
                    n,
                    joined([label] + [v for (v,) in names]),
                    joined(concepts),
                    joined(history),
                    joined(sorted(authorities)),
                ),
            )
        out.execute("create index cards_type on cards(type,n)")
        out.execute("insert into ft(ft) values('optimize')")
    os.replace(temp, target)


def build_presence(root, edition, output):
    """Prepare compact availability flags without rebuilding the discovery database."""
    if not re.fullmatch(r"ed-[0-9a-f]{20}", edition):
        raise ValueError("Expected an immutable data edition identifier")
    binding = root / "edition.json"
    if binding.is_file() and json.loads(binding.read_text(encoding="utf-8"))["id"] != edition:
        raise ValueError("Catalogue release belongs to another edition")

    flags = bytearray(1)
    with opened(root / "catalogue.sqlite") as source, opened(root / "discovery.sqlite") as search:
        release = source.execute("select value from meta where key='release'").fetchone()[0]
        if release != search.execute("select value from version where key='release'").fetchone()[0]:
            raise ValueError("Discovery index belongs to another catalogue release")
        profiles = source.execute("select id,profile from entities order by id")
        cards = search.execute("select n,id from cards order by n")
        for profile, card in zip_longest(profiles, cards):
            if profile is None or card is None or profile[0] != card[1] or card[0] != len(flags):
                raise ValueError("Discovery and catalogue record identifiers differ")
            row = decoded(profile[1])
            flags.append(sum(bit for kind, bit in PRESENCE_BITS.items() if row.get(kind + "_count", 0)))

    descriptor = {
        "format": PRESENCE_FORMAT, "edition": edition, "catalogue": release,
        "records": len(flags) - 1, "sha256": sha256(flags).hexdigest(),
        "flags": b64encode(zlib.compress(flags)).decode("ascii"),
    }
    output.mkdir(parents=True, exist_ok=True)
    with (output / PRESENCE_FILE).open("x", encoding="utf-8") as target:
        target.write(json.dumps(descriptor, separators=(",", ":")) + "\n")
    return descriptor["records"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--presence-output", type=Path, help="Prepare edition-bound availability flags instead")
    p.add_argument("--edition", help="Immutable edition fingerprint for the availability flags")
    options = p.parse_args()
    if options.presence_output:
        if not options.edition:
            p.error("--presence-output requires --edition")
        print(build_presence(options.directory, options.edition, options.presence_output))
    else:
        build(options.directory)
