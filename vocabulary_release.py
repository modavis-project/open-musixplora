"""Bind the public concept registry and multilingual search to a catalogue release."""

import hashlib
import json
import zlib
from pathlib import Path

from vocabulary import list_concepts


def bind_vocabulary(db):
    records = list_concepts()
    db.execute(
        "create table vocabulary(id text primary key,scheme text,code text,body blob not null) without rowid"
    )
    db.executescript("""
      create temp table concept_alias(src_kind text,src_term text collate nocase,dst_kind text,alias text collate nocase,
        primary key(src_kind,src_term,dst_kind,alias)) without rowid;
      create index if not exists terms_kind_value on term_usage(kind,term collate nocase,entity_id);
    """)
    total = 0
    english = 0
    for r in records:
        body = json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode()
        db.execute(
            "insert into vocabulary values(?,?,?,?)",
            (r["id"], r["scheme"], r.get("code"), zlib.compress(body, 1)),
        )
        scheme = r["scheme"]
        if scheme == "relationship-role":
            src_kind = "source-role:" + str(r["relationship_type"])
            key = r["labels"]["de"]
        elif r.get("code") not in (None, ""):
            src_kind = scheme
            key = scheme + "/" + str(r["code"])
        else:
            src_kind = "concept-source:" + scheme
            key = r["labels"]["de"]
        labels = set(r.get("labels", {}).values())
        for words in r.get("aliases", {}).values():
            labels.update(words)
        for form in r.get("forms", []):
            labels.update(form.get("labels", {}).values())
        labels.add(r["id"])
        db.executemany(
            "insert or ignore into concept_alias values(?,?,?,?)",
            ((src_kind, key, scheme, x) for x in labels if x),
        )
        total += 1
        english += bool(r.get("labels", {}).get("en"))
    # Materialize anchor matches once before inserting additional aliases into the same table.
    db.execute("""create temp table matched_concepts as select distinct u.entity_id,a.dst_kind,a.alias from
              concept_alias a join term_usage u indexed by terms_kind_value
              on u.kind=a.src_kind and u.term=a.src_term""")
    db.execute("insert or ignore into term_usage select * from matched_concepts")
    db.executescript("drop table matched_concepts; drop table concept_alias;")
    digest = hashlib.sha256()
    for name in ("vocabulary.py", "vocabulary-data.json"):
        digest.update(Path(__file__).with_name(name).read_bytes())
    return digest.hexdigest(), total, english
