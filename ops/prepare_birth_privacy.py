"""Rebuild a sealed catalogue without the birth facts selected in a private policy.

The candidate never contains the policy, the review receipt or deleted SQLite pages.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_release import collect_usage, pack
from catalogue import decoded
from ops.prepare_place_package import prepare as place_manifest
from place_snapshot import canonical
from place_snapshot_static import build_archive

PUBLIC_COUNT = "privacy_masked_person_records"


def write_json(path, value):
    with path.open("xb") as stream:
        stream.write(canonical(value) + b"\n")


def birth_place(item):
    term = item.get("controlled_term") or {}
    return str(item.get("source_role")) == "1." or (
        term.get("scheme") == "musixplora:place-role"
        and str(term.get("code")) == "1."
    )


def birth_fact(item):
    return item.get("type") == "birth" or (
        item.get("category") == "place" and birth_place(item)
    )


def birth_link(item):
    term = item.get("controlled_term") or {}
    return term.get("scheme") == "musixplora:place-role" and str(term.get("code")) == "1."


def evidence_id(url):
    return str(url).rsplit("/", 1)[-1]


def without_evidence(item, hidden):
    if "evidence" not in item:
        return item
    return {
        **item,
        "evidence": [
            url for url in item["evidence"] if evidence_id(url) not in hidden
        ],
    }


def omitted_evidence(sections):
    evidence = {item["id"]: item["collection"] for item in sections["evidence"]}
    omitted = set()
    for statement in sections["statements"]:
        if not birth_fact(statement):
            continue
        category = "Person record" if statement.get("type") == "birth" else "Place statement"
        omitted.update(
            key for url in statement.get("evidence", [])
            if evidence.get(key := evidence_id(url)) == category
        )
    return omitted


def is_legacy_payload(item, blocked_urls):
    uri = item.get("uri")
    return bool(
        item.get("scheme") == "zenodo-json"
        or uri in blocked_urls
        or item.get("value") in blocked_urls
    )


def mask_person(profile, sections, hidden, blocked_urls):
    """Keep the original person and other statements, with dense public paging."""
    keep = {
        "statements": lambda item: not birth_fact(item),
        "relationships": lambda item: not birth_link(item),
        "identifiers": lambda item: not is_legacy_payload(item, blocked_urls),
        "evidence": lambda item: item["id"] not in hidden,
    }
    cleaned = {
        kind: [
            without_evidence(item, hidden) for item in items if keep[kind](item)
        ]
        for kind, items in sections.items()
    }
    person = {**profile, "identifiers": cleaned["identifiers"][:25]}
    for name, values in cleaned.items():
        person[name + "_count"] = len(values)
    for name, category in (
        ("names", "name"), ("dates", "date"), ("places", "place"),
        ("classifications", "classification"), ("facts", "fact"),
    ):
        if name not in profile:
            continue
        values = [
            {k: v for k, v in item.items() if k != "category"}
            for item in cleaned["statements"]
            if item.get("category") == category
        ]
        person[name] = values[:25]
        person.pop(name + "_count", None)
        if len(values) > 25:
            person[name + "_count"] = len(values)
    return person, cleaned


def database(source, target, ids, blocked_urls):
    stats = {}
    hidden = set()
    with closing(sqlite3.connect(target, uri=True)) as db:
        db.executescript(
            "pragma journal_mode=off; pragma synchronous=off; "
            "pragma temp_store=memory; pragma cache_size=-65536;"
        )
        db.execute("attach ? as frozen", (source.resolve().as_uri() + "?mode=ro&immutable=1",))
        db.executescript(
            "create temp table selected(id text primary key) without rowid;"
            "create temp table sealed_evidence(id text primary key) without rowid;"
        )
        db.executemany("insert into selected values(?)", ((i,) for i in ids))
        layout = db.execute(
            "select type,name,sql from frozen.sqlite_schema where sql is not null "
            "and name not like 'sqlite_%' order by type desc"
        ).fetchall()
        profiles = {}
        for identifier, typ, body in db.execute(
            "select id,type,profile from frozen.entities join selected using(id)"
        ):
            if typ != "Person":
                raise ValueError("A reviewed identifier is not a Person")
            sections = defaultdict(list, {k: [] for k in (
                "statements", "relationships", "evidence", "identifiers"
            )})
            for kind, blob in db.execute(
                "select kind,body from frozen.items where entity_id=? order by kind,seq",
                (identifier,),
            ):
                sections[kind].append(decoded(blob))
            hidden.update(omitted_evidence(sections))
            profiles[identifier] = decoded(body), sections
        if set(profiles) != ids:
            raise ValueError("The reviewed person IDs do not match the frozen catalogue")
        db.executemany("insert into sealed_evidence values(?)", ((key,) for key in hidden))
        restrictions = {
            "entities": " where id not in (select id from selected)",
            "items": " where entity_id not in (select id from selected)",
            "term_usage": " where entity_id not in (select id from selected)",
            "authority": " where entity_id not in (select id from selected)",
            "evidence_records": " where id not in (select id from sealed_evidence)",
        }
        for kind, table, sql in layout:
            if kind != "table":
                continue
            # All schemas are from the trusted, frozen catalogue. Quote identifiers.
            quoted = '"' + table.replace('"', '""') + '"'
            db.execute(sql)
            db.execute(
                f"insert into {quoted} select * from frozen.{quoted}"
                + restrictions.get(table, "")
            )
        totals = Counter()
        for identifier, (profile, sections) in profiles.items():
            masked, safe = mask_person(profile, sections, hidden, blocked_urls)
            db.execute(
                "insert into entities select id,type,label,status,? from frozen.entities where id=?",
                (pack(masked), identifier),
            )
            for kind, items in safe.items():
                db.executemany(
                    "insert into items values(?,?,?,?)",
                    ((identifier, kind, seq, pack(row)) for seq, row in enumerate(items)),
                )
                totals[kind] += len(sections[kind]) - len(items)
            db.executemany(
                "insert or ignore into authority values(?,?,?)",
                (
                    (identifier, item["scheme"], item["value"])
                    for item in safe["identifiers"] if item.get("scheme") and item.get("value")
                ),
            )
            db.executemany(
                "insert or ignore into term_usage values(?,?,?)",
                (
                    (identifier, kind, term)
                    for kind, term in collect_usage(safe["statements"], safe["relationships"])
                ),
            )
            stats[identifier] = {
                "birth_date_statements": sum(
                    item.get("type") == "birth" for item in sections["statements"]
                ),
                "birthplace_statements": sum(
                    item.get("category") == "place" and birth_place(item)
                    for item in sections["statements"]
                ),
                "source_rows_withheld": sorted(omitted_evidence(sections)),
            }
        for kind, _, sql in layout:
            if kind in {"index", "view"}:
                db.execute(sql)
        meta = dict(db.execute("select key,value from meta"))
        projection_seed = hashlib.sha256(
            b"open-musiXplora\x00birth-privacy\x001\x00"
            + meta["projection_hash"].encode()
            + canonical(sorted(ids))
            + Path(__file__).read_bytes()
        ).hexdigest()
        release = "mxp-" + hashlib.sha256(
            (projection_seed + meta["vocabulary_hash"]).encode()
        ).hexdigest()[:16]
        coverage = json.loads(meta["coverage"])
        for key, amount in totals.items():
            coverage["public"][key] -= amount
        coverage[PUBLIC_COUNT] = len(ids)
        db.executemany(
            "insert or replace into meta values(?,?)",
            [
                ("release", release),
                ("projection_version", "3"),
                ("projection_hash", projection_seed),
                ("coverage", canonical(coverage).decode()),
                (PUBLIC_COUNT, str(len(ids))),
                *[(key, str(int(meta[key]) - amount)) for key, amount in totals.items()],
            ],
        )
        db.execute("analyze main")
        db.commit()
        if db.execute("pragma quick_check").fetchone() != ("ok",):
            raise ValueError("Candidate catalogue failed SQLite integrity verification")
    return release, stats


def mask_places(snapshot, ids, release):
    """Remove reverse birth memberships and recount the remaining distribution."""
    snapshot["catalogue_release"] = release
    drops = defaultdict(int)
    groups = Counter()
    status = Counter()
    for identifier, place in snapshot["places"].items():
        original = []
        for group in place["role_groups"]:
            if group["source_code"] == "1.":
                members = [m for m in group["members"] if m["id"] not in ids]
                for member in group["members"]:
                    if member["id"] in ids:
                        drops[member["id"]] += 1
                if len(members) != len(group["members"]):
                    # The original response hash and URL would point at unfiltered data.
                    place.pop("payload_sha256", None)
                    place.pop("source_url", None)
                group["members"] = members
            if group["members"]:
                original.append(group)
            for member in group["members"]:
                groups[identifier, group["source_code"], member["id"]] += 1
                status[member["catalogue_status"]] += 1
        place["role_groups"] = original
    if drops:
        snapshot["provenance"]["fixity"] = (
            "Where present, payload_sha256 identifies the retained source response. "
            "The manifest verifies the distributed projection."
        )
    identifiers = {member for _, _, member in groups}
    pairs = {(place, member) for place, _, member in groups}
    unresolved = {
        m["id"] for place in snapshot["places"].values() for group in place["role_groups"]
        for m in group["members"] if m["catalogue_status"] == "unresolved"
    }
    snapshot["counts"].update(
        role_memberships=sum(groups.values()),
        distinct_role_memberships=len(groups),
        distinct_place_member_pairs=len(pairs),
        distinct_member_ids=len(identifiers),
        unresolved_member_ids=len(unresolved),
        duplicate_role_memberships=sum(groups.values()) - len(groups),
        duplicate_pairs_across_roles=len(groups) - len(pairs),
    )
    snapshot["membership_by_catalogue_status"] = dict(status)
    snapshot.pop("version", None)
    snapshot["version"] = "ps-" + hashlib.sha256(canonical(snapshot)).hexdigest()[:20]
    return dict(drops)


def mask_concordance(content, ids):
    """Remove links specifically serving the older, unfiltered person JSON."""
    records = content["records"]
    drops = {}
    for identifier in ids & records.keys():
        safe = [row for row in records[identifier] if row["scheme"] != "zenodo-json"]
        removed = len(records[identifier]) - len(safe)
        if removed:
            drops[identifier] = removed
        if safe:
            records[identifier] = safe
        else:
            del records[identifier]
    counts = content["counts"]
    sources = Counter(item["source"] for rows in records.values() for item in rows)
    for key in content["sources"]:
        counts[key] = sources[key]
    counts.update(
        native_ids=len(records),
        in_both_sources=sum(len({row["source"] for row in rows}) > 1 for rows in records.values()),
        multiple_values_in_one_scheme=sum(
            any(count > 1 for count in Counter(row["scheme"] for row in rows).values())
            for rows in records.values()
        ),
    )
    content["version"] = "xc-" + hashlib.sha256(
        canonical({"sources": content["sources"], "records": records})
    ).hexdigest()[:20]
    return drops


def write_concordance(path, data):
    write_json(path / "external-concordance.json", data)
    with (
        (path / "external-concordance.csv.gz").open("xb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=6) as out,
        io.TextIOWrapper(out, encoding="utf-8", newline="") as stream,
    ):
        writer = csv.writer(stream)
        writer.writerow([
            "original_id", "target_scheme", "target_value", "target_uri", "source",
            "source_doi", "source_license", "source_evidence", "concordance_version",
        ])
        for identifier, items in sorted(data["records"].items()):
            for item in items:
                source = data["sources"][item["source"]]
                writer.writerow([
                    identifier, item["scheme"], item["value"], item["uri"], item["source"],
                    source["doi"], source["license"], canonical(item["evidence"]).decode(),
                    data["version"],
                ])


def prepare(source, destination, policy_path, receipt):
    if destination.exists() or receipt.exists():
        raise FileExistsError("Candidate and private receipt must have fresh paths")
    if policy_path.resolve().is_relative_to(destination.resolve()) or receipt.resolve().is_relative_to(destination.resolve()):
        raise ValueError("The privacy policy and receipt belong outside the candidate")
    policy = json.loads(policy_path.read_bytes())
    people = policy["people"]
    ids = {entry["id"] for entry in people if entry.get("id")}
    if policy.get("schema") != 1 or not ids or (len(ids) != sum(bool(p.get("id")) for p in people)):
        raise ValueError("Invalid privacy review policy")
    if not all(entry.get("name") and (entry.get("id") or entry.get("matched") is False) for entry in people):
        raise ValueError("Every requested person needs an ID or documented unmatched status")

    concordance = json.loads((source / "downloads" / "external-concordance.json").read_bytes())
    blocked = set()
    for identifier in ids:
        for item in concordance["records"].get(identifier, []):
            if item["scheme"] == "zenodo-json":
                url = item["uri"]
                blocked.add(url)
                record = url.split("/records/", 1)[-1].split("/", 1)[0]
                blocked.update({
                    "https://zenodo.org/records/" + record,
                    "https://zenodo.org/record/" + record,
                    "https://doi.org/10.5281/zenodo." + record,
                })
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".masked-build-") as work:
        candidate = Path(work) / "release"
        candidate.mkdir()
        release, stats = database(source / "catalogue.sqlite", candidate / "catalogue.sqlite", ids, blocked)
        shutil.copyfile(source / "vocabulary-data.json", candidate / "vocabulary-data.json")
        public = candidate / "public-data"
        public.mkdir()
        snapshot = json.loads((source / "public-data" / "place-snapshot.json").read_bytes())
        removed_places = mask_places(snapshot, ids, release)
        write_json(public / "place-snapshot.json", snapshot)
        build_archive(snapshot, public / "place-snapshot.zip")
        place_manifest(public)
        companion = candidate / "companion"
        companion.mkdir()
        removed_links = mask_concordance(concordance, ids)
        write_concordance(companion, concordance)
        with os.fdopen(os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as private:
            private.write(canonical({
                "schema": 1,
                "source_edition": source.name,
                "release": release,
                "requested": len(people),
                "matched": len(ids),
                "people": [
                    {**entry, **stats.get(entry.get("id"), {}),
                     "inverse_birthplace_memberships": removed_places.get(entry.get("id"), 0),
                     "historical_json_links_withheld": removed_links.get(entry.get("id"), 0)}
                    for entry in people
                ],
            }) + b"\n")
        candidate.rename(destination)
    return {PUBLIC_COUNT: len(ids), "release": release, "place_snapshot": snapshot["version"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source, args.destination, args.policy, args.receipt)))
