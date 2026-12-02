"""Apply cataloguer-authored descriptions, source language codes and exact authority notation.

The same operation runs within a new full build and when qualifying the v1
candidate as an incremental predecessor. All modifications concern owned
entities and use the source row's pre-existing opaque evidence identity.
"""

import hashlib
import json
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from release_fields import text_value, PRIVATE_PATH


def pack(value):
    return zlib.compress(
        json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(), 1
    )


def unpack(value):
    return json.loads(zlib.decompress(value))


def records(arc, name):
    if name not in arc.by_name:
        return
    number, _, token, _, _ = arc.by_name[name]
    for row, start, width in arc.index.execute(
        "select row_number,start,length from raw_row where file_id=? order by row_number",
        (number,),
    ):
        original = json.loads(arc.files[number][start : start + width])
        yield original, "/api/v1/evidence/" + token + "-" + str(row)


def gather(arc):
    extra = defaultdict(list)
    languages = defaultdict(dict)
    identifiers = defaultdict(dict)
    for row, e in records(arc, "casae_master"):
        if (v := row.get("F41Z")) and not PRIVATE_PATH.search(v):
            extra[row["F41"]].append(
                ("names", {"component": "catalogue_label", "value": v, "evidence": [e]})
            )
        if v := text_value(row.get("F61")):
            extra[row["F41"]].append(
                ("facts", {"type": "chronology", "value": v, "evidence": [e]})
            )
    for row, e in records(arc, "loci_master"):
        for field in ("F72", "F887", "F889"):
            if v := text_value(row.get(field)):
                extra[row["F41"]].append(
                    (
                        "facts",
                        {"type": "source_reference_note", "value": v, "evidence": [e]},
                    )
                )
    for row, e in records(arc, "artikel"):
        # The short catalogue summary is in <article><info>; third-party article bodies and quotations stay closed.
        if m := re.search(
            r"<article\b[^>]*>\s*<info\b[^>]*>(.*?)(?:</info>|</article>|$)",
            row.get("F71") or "",
            re.I | re.S,
        ):
            if (v := text_value(m[1])) and v.strip():
                extra[row["F41"]].append(
                    (
                        "facts",
                        {
                            "type": "catalogue_description",
                            "value": v.strip(),
                            "evidence": [e],
                        },
                    )
                )
    for row, e in records(arc, "loci_name"):
        if row.get("F32V"):
            languages[row["F41"]][e] = row["F32V"]
    for table in ("konkordanz", "konkordanzBMLO"):
        for row, e in records(arc, table):
            v = row.get("F45")
            if (
                v
                and row.get("Referenz")
                and text_value(v) != v
                and not PRIVATE_PATH.search(v)
            ):
                identifiers[row["F41"]][e] = v
    return extra, languages, identifiers


def apply(db, arc):
    extra, lang, authority = gather(arc)
    # Native identifiers can look like markup. Their exact bytes remain part of every public identity.
    for identifier, title in arc.index.execute("select entity_id,title from entity"):
        if text_value(identifier) != identifier:
            raw = db.execute(
                "select profile,label from entities where id=?", (identifier,)
            ).fetchone()
            doc = unpack(raw[0])
            doc["id"] = identifier
            label = identifier if title == identifier else raw[1]
            doc["label"] = label
            db.execute(
                "update entities set label=?,profile=? where id=?",
                (label, pack(doc), identifier),
            )
            db.execute(
                "insert or ignore into entity_names values(?,?)", (identifier, label)
            )
    increments = Counter()
    for identifier in sorted(extra.keys() | lang.keys() | authority.keys()):
        profile = unpack(
            db.execute(
                "select profile from entities where id=?", (identifier,)
            ).fetchone()[0]
        )
        added = extra.get(identifier, [])
        if added or identifier in lang:
            original = list(
                db.execute(
                    "select seq,body from items where entity_id=? and kind='statements' order by seq",
                    (identifier,),
                )
            )
            names = []
            facts = []
            rows = []
            for seq, body in original:
                item = unpack(body)
                if item["category"] == "name":
                    codes = [
                        lang[identifier][e]
                        for e in item.get("evidence", [])
                        if e in lang.get(identifier, {})
                    ]
                    if codes:
                        item["source_language_code"] = codes[0]
                        db.execute(
                            "update items set body=? where entity_id=? and kind='statements' and seq=?",
                            (pack(item), identifier, seq),
                        )
                    names.append({k: v for k, v in item.items() if k != "category"})
                elif item["category"] == "fact":
                    facts.append({k: v for k, v in item.items() if k != "category"})
            for section, item in added:
                if section == "names":
                    names.append(item)
                    db.execute(
                        "insert or ignore into entity_names values(?,?)",
                        (identifier, item["value"]),
                    )
                else:
                    facts.append(item)
                rows.append(
                    {"category": "name" if section == "names" else "fact", **item}
                )
            db.executemany(
                "insert into items values(?,'statements',?,?)",
                ((identifier, len(original) + i, pack(r)) for i, r in enumerate(rows)),
            )
            for group, content in [("names", names), ("facts", facts)]:
                if content:
                    profile[group] = content[:25]
                    if len(content) > 25:
                        profile[group + "_count"] = len(content)
            profile["statements_count"] = len(original) + len(rows)
            increments["statements"] += len(rows)
        if identifier in authority:
            items = []
            for seq, body in db.execute(
                "select seq,body from items where entity_id=? and kind='identifiers' order by seq",
                (identifier,),
            ):
                item = unpack(body)
                corrected = {
                    authority[identifier][e]
                    for e in item["evidence"]
                    if e in authority[identifier]
                }
                if len(corrected) > 1:
                    raise ValueError(
                        "Conflicting original authority literals on a single identifier"
                    )
                if corrected and item.get("value") != next(iter(corrected)):
                    item["value"] = next(iter(corrected))
                    db.execute(
                        "update items set body=? where entity_id=? and kind='identifiers' and seq=?",
                        (pack(item), identifier, seq),
                    )
                items.append(item)
            db.execute("delete from authority where entity_id=?", (identifier,))
            db.executemany(
                "insert or ignore into authority values(?,?,?)",
                (
                    (identifier, i["scheme"], i["value"])
                    for i in items
                    if i.get("value")
                ),
            )
            profile["identifiers"] = items[:25]
        db.execute(
            "update entities set profile=? where id=?", (pack(profile), identifier)
        )
    return increments


def bind_release(db, snapshot, vocab_hash):
    release = hashlib.sha256(snapshot.encode())
    for name in (
        "build_release.py",
        "public_projection.py",
        "semantics.py",
        "release_fields.py",
        "vocabulary_release.py",
        "release_supplement.py",
    ):
        release.update(Path(__file__).with_name(name).read_bytes())
    db.execute(
        "insert or replace into meta values('projection_hash',?)",
        (release.hexdigest(),),
    )
    release.update(vocab_hash.encode())
    version = "mxp-" + release.hexdigest()[:16]
    db.execute("insert or replace into meta values('projection_version','2')")
    db.execute("insert or replace into meta values('release',?)", (version,))
    return version
