"""Preserve the 24-place July 2026 resultLoci snapshot as a separate supplement."""

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import urlsplit
import zlib

DEFAULT = Path(__file__).with_name("public-data") / "place-snapshot.json"


@lru_cache(maxsize=1)
def load_snapshot(path=None):
    """Return the public snapshot. Keys in places are exact, case-sensitive IDs."""
    return json.loads(Path(path or DEFAULT).read_bytes())


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def readonly(path):
    return sqlite3.connect(
        Path(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True
    )


def texts(value):
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(s, str) for s in value):
        return list(value)
    raise ValueError("Unexpected source label shape")


def external_uri(value):
    if not isinstance(value, str):
        return None
    clean = value.strip()
    if not clean or re.search(r"[\x00-\x20\x7f]", clean):
        return None
    try:
        u = urlsplit(clean)
        host = (u.hostname or "").lower()
        if (
            u.scheme not in ("http", "https")
            or "." not in host
            or u.username
            or u.password
        ):
            return None
        if host in ("localhost", "127.0.0.1") or host.endswith(
            (".local", ".internal", ".localhost")
        ):
            return None
    except ValueError:
        return None
    return clean


def name_rows(payload):
    names = payload["names"]
    data = names["nameData"]
    rows = []
    for value in texts(names["displayName"]):
        rows.append({"value": value, "kind": "display"})
    for value, code in data.get("languages", []):
        item = {"value": value, "kind": "language_variant"}
        if code:
            item["language_code"] = code
        rows.append(item)
    for key, kind in (("additional", "variant"), ("districts", "district")):
        rows.extend({"value": value, "kind": kind} for value in texts(data.get(key)))
    return rows


def references(payload, statuses, vocabulary, catalogue_types):
    def endpoint(row):
        identifier = str(row[0])
        return {
            "id": identifier,
            "labels": texts(row[1]),
            "catalogue_status": statuses.get(identifier, "unresolved"),
        }

    hierarchies = [
        {
            side: [endpoint(r) for r in path.get(side, [])]
            for side in ("before", "after")
        }
        for path in payload.get("hierarchies", [])
    ]
    groups = []
    event_groups = payload["events"]
    if event_groups == []:
        event_groups = {}
    if not isinstance(event_groups, dict):
        raise ValueError("Unexpected role group shape")
    for code, entries in event_groups.items():
        concept = vocabulary.get(code)
        group = {"source_code": code, "members": []}
        if concept:
            group.update(labels=concept["labels"], concept_id=concept["id"])
        else:
            group["term_status"] = "unmapped"
        for label, ident, display in entries:
            member = {
                "id": ident,
                "label": label,
                "source_display_label": display,
                "catalogue_status": statuses.get(ident, "unresolved"),
            }
            if ident in catalogue_types:
                member["catalogue_type"] = catalogue_types[ident]
            group["members"].append(member)
        groups.append(group)
    return hierarchies, groups


def project(
    identifier,
    payload,
    normalized,
    snapshot_time,
    statuses,
    identifiers,
    vocabulary,
    catalogue_types,
):
    if type(payload.get("public")) is not bool or payload.get("mxpId") != identifier:
        raise ValueError("Source response identity or flag validation failed")
    if statuses.get(identifier) != "master":
        raise ValueError("The selected place has no preserved master record")
    names = name_rows(payload)
    label = next(row["value"] for row in names if row["kind"] == "display")
    authority = []
    for scheme, values in payload.get("ids", {}).items():
        if scheme in ("ID", "Vorzugsansetzung"):
            continue
        for value in values:
            identifier_value = value[0] if isinstance(value, list) else value
            if not identifier_value:
                continue
            row = {
                "scheme": scheme,
                "value": str(identifier_value),
                "catalogue_match": (scheme, str(identifier_value)) in identifiers,
            }
            if (
                isinstance(value, list)
                and len(value) > 1
                and (uri := external_uri(value[1]))
            ):
                row["uri"] = uri
            authority.append(row)
    coordinates = []
    for point in payload.get("mapPlaces", []):
        labelset, lat, lon, role, target, marker = point
        item = {
            "labels": texts(labelset),
            "source_id": target,
            "source_role": role,
            "source_marker": marker,
            "source_latitude": lat,
            "source_longitude": lon,
        }
        if lat != "" and lon != "":
            y, x = float(lat), float(lon)
            if not (
                math.isfinite(y)
                and math.isfinite(x)
                and -90 <= y <= 90
                and -180 <= x <= 180
            ):
                raise ValueError("Unexpected coordinates")
            item.update(latitude=y, longitude=x)
        coordinates.append(item)
    links = []
    placeholders = []
    for category, source_groups in payload.get("links", []):
        for group in source_groups:
            for site in group:
                for original in site.get("target", []):
                    if original == "":
                        placeholders.append(
                            {"category": category, "label": site["displayName"]}
                        )
                    elif uri := external_uri(original):
                        link = {
                            "category": category,
                            "label": site.get("displayName") or uri,
                            "uri": uri,
                        }
                        if uri != original:
                            link["source_uri"] = original
                        links.append(link)
                    else:
                        raise ValueError("Unrecognized nonempty source URL")
    hierarchies, groups = references(payload, statuses, vocabulary, catalogue_types)
    pref = [
        s
        for values in payload.get("ids", {}).get("Vorzugsansetzung", [])
        for s in texts(values)
        if s
    ]
    rec = {
        "id": identifier,
        "label": label,
        "catalogue_status": statuses[identifier],
        "source_url": "https://musixplora.de/mxp/" + identifier,
        "recorded_at": normalized["source"]["retrieved_at"],
        "snapshot_written_at": snapshot_time,
        "payload_sha256": hashlib.sha256(canonical(payload)).hexdigest(),
        "source_catalogue_version": payload.get("version") or None,
        "source_public_flag": payload["public"],
        "names": names,
        "source_preferred_forms": pref,
        "place_types": [v[0] for v in payload.get("type", []) if v and v[0]],
        "coordinates": coordinates,
        "identifiers": authority,
        "hierarchies": hierarchies,
        "role_groups": groups,
        "links": links,
        "link_placeholders": placeholders,
    }
    # This is a name in the original publicly served payload, distinct from its display string.
    if alt := payload["names"].get("internalName"):
        if alt != label:
            rec["source_catalogue_name"] = alt
    return rec


def build(source, receipt_path, catalogue, output):
    receipt = json.loads(receipt_path.read_bytes())
    if (
        receipt.get("gate_result") != "approved"
        or receipt.get("rejected_count")
        or sha(source) != receipt["sqlite_sha256"]
    ):
        raise ValueError(
            "Retained source or receipt does not match the approved acquisition"
        )
    with readonly(source) as src, readonly(catalogue) as db:
        statuses = dict(db.execute("select id,status from entities"))
        catalogue_types = dict(db.execute("select id,type from entities"))
        release = db.execute("select value from meta where key='release'").fetchone()[0]
        terms = {
            r["code"]: r
            for (b,) in db.execute(
                "select body from vocabulary where scheme='place-role'"
            )
            if (r := json.loads(zlib.decompress(b)))
        }
        places = {}
        for ident, stamp, body in src.execute(
            "select mxp_id,retrieved_at,transformed_json from entities order by mxp_id"
        ):
            normalized = json.loads(body)
            raw = normalized["extensions"]["musixplora"]["raw_rows"]
            if len(raw) != 1 or raw[0]["source_table"] != "official_api.resultLoci":
                raise ValueError("Unexpected capture")
            authority = set(
                db.execute(
                    "select scheme,value from authority where entity_id=?", (ident,)
                )
            )
            places[ident] = project(
                ident,
                raw[0]["row"],
                normalized,
                stamp,
                statuses,
                authority,
                terms,
                catalogue_types,
            )
    if (
        set(places) != set(receipt["stable_ids"])
        or len(places) != receipt["validated_count"]
    ):
        raise ValueError("Receipt identity list mismatch")
    triples = Counter()
    by_pair = set()
    unknown = set()
    sources = set()
    before = set()
    after = set()
    authorities = Counter()
    counts = Counter(places=len(places))
    status_counts = Counter()
    for ident, place in places.items():
        counts["name_assignments"] += len(place["names"])
        counts["language_tagged_names"] += sum(
            "language_code" in n for n in place["names"]
        )
        counts["populated_coordinates"] += sum(
            "latitude" in c for c in place["coordinates"]
        )
        counts["empty_coordinate_rows"] += sum(
            "latitude" not in c for c in place["coordinates"]
        )
        counts["hierarchy_paths"] += len(place["hierarchies"])
        counts["link_occurrences"] += len(place["links"])
        counts["link_placeholders"] += len(place["link_placeholders"])
        for ref in place["identifiers"]:
            authorities[ref["catalogue_match"]] += 1
        for path in place["hierarchies"]:
            before.update((ident, x["id"]) for x in path["before"] if x["id"] != ident)
            after.update((ident, x["id"]) for x in path["after"] if x["id"] != ident)
        for group in place["role_groups"]:
            for m in group["members"]:
                triples[ident, group["source_code"], m["id"]] += 1
                by_pair.add((ident, m["id"]))
                sources.add(m["id"])
                status_counts[m["catalogue_status"]] += 1
                if m["catalogue_status"] == "unresolved":
                    unknown.add(m["id"])
    counts.update(
        ancestor_pairs=len(before),
        following_place_pairs=len(after),
        role_memberships=sum(triples.values()),
        distinct_role_memberships=len(triples),
        distinct_place_member_pairs=len(by_pair),
        distinct_member_ids=len(sources),
        unresolved_member_ids=len(unknown),
        duplicate_role_memberships=sum(triples.values()) - len(triples),
        duplicate_pairs_across_roles=len(triples) - len(by_pair),
        authority_matches=authorities[True],
        supplementary_authorities=authorities[False],
    )
    data = {
        "catalogue_release": release,
        "places": places,
        "retrieved_at": max(x["recorded_at"] for x in places.values()),
        "counts": dict(counts),
        "membership_by_catalogue_status": dict(status_counts),
        "provenance": {
            "source": "musiXplora public resultLoci API, retained by MODAVIS Aggregator",
            "endpoint": receipt["official_endpoint"],
            "command": "resultLoci",
            "run_id": receipt["run_id"],
            "selection_basis": receipt["selection_basis"],
            "source_sqlite_sha256": receipt["sqlite_sha256"],
            "receipt_sha256": sha(receipt_path),
            "receipt_schema": receipt["schema_version"],
            "policy_version": receipt["policy_version"],
            "policy_sha256": receipt["policy_sha256"],
            "accepted_records": receipt["validated_count"],
            "rejected_records": receipt["rejected_count"],
            "recorded_at_range": [
                min(x["recorded_at"] for x in places.values()),
                max(x["recorded_at"] for x in places.values()),
            ],
            "fixity": "payload_sha256 covers the decoded resultLoci response, serialized with UTF-8, sorted keys and compact JSON separators. It does not represent original HTTP-transfer bytes.",
        },
        "rights": {
            "scope": "Catalogue metadata and descriptive text are cleared for public bulk redistribution.",
            "external_links": "Linked third-party resources retain their own rights. No third-party media files are included.",
        },
        "interpretation": {
            "hierarchies": "before and after reproduce each ordered path or list in the API response. Before includes the selected place when recorded. A direct parent-child edge or transitive ancestor relation inferred from these lists is a derived assertion.",
            "source_public_flag": "Verbatim boolean named public in the decoded resultLoci response. All 24 were served by the official public API. The response does not define the flag as a licence or rights determination.",
            "coordinates": "The original map-point tuple also ends with a marker, preserved as source_marker without interpreting its undocumented value.",
            "link_placeholders": "Some source website labels had an empty target. They are retained as category and label only.",
            "member_type": "The original [heading, ID, display text] member tuple supplies no entity type. catalogue_type, when present, is taken from the separate sealed edition.",
            "role_groups": "The archived response groups members by original place-role code. The member is recorded in that role relative to this place. The groups are not individual event records.",
            "catalogue_status": "master and reference_only describe the separate sealed catalogue. An unresolved target occurs by exact ID in this snapshot but has no record in the sealed catalogue.",
            "recorded_at": "Timestamp assigned by the acquisition normalizer after receiving an individual result. The common SQLite snapshot_written_at is the write time.",
        },
    }
    data["version"] = "ps-" + hashlib.sha256(canonical(data)).hexdigest()[:20]
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
        staging = Path(tmp.name)
        try:
            tmp.write(canonical(data) + b"\n")
            tmp.flush()
            os.fsync(tmp.fileno())
            os.chmod(staging, 0o644)
            os.replace(staging, output)
        finally:
            staging.unlink(missing_ok=True)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "receipt", "catalogue", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    d = build(args.source, args.receipt, args.catalogue, args.output)
    print(
        json.dumps(
            {
                "version": d["version"],
                "sha256": sha(args.output),
                "bytes": args.output.stat().st_size,
                "counts": d["counts"],
                "status": d["membership_by_catalogue_status"],
            }
        )
    )
