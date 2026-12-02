"""Extract the published Zenodo dictionary links and POD actor concordance as an independent supplement."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

DICTIONARY = "11581621"
POD = "22308263"
ORIGIN = "https://zenodo.org/api/records/"


def fetch(url):
    with urlopen(
        Request(url, headers={"User-Agent": "openMusiXplora catalogue compiler"}),
        timeout=30,
    ) as r:
        if r.status != 200:
            raise ValueError("Zenodo did not return a release document")
        return r.read()


def artifact(record, name):
    f = next(f for f in record["files"] if f["key"] == name)
    body = fetch(f["links"]["self"])
    if (
        len(body) != f["size"]
        or "md5:" + hashlib.md5(body, usedforsecurity=False).hexdigest()
        != f["checksum"]
    ):
        raise ValueError("Repository metadata does not match downloaded file: " + name)
    return body


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def reference(record):
    m = record["metadata"]
    return {
        "title": m["title"],
        "version": m["version"],
        "publication_date": m["publication_date"],
        "doi": record["doi"],
        "uri": record["doi_url"],
        "creators": [a["name"] for a in m["creators"]],
        "license": m["license"]["id"],
        "rights_uri": "https://creativecommons.org/licenses/by/4.0/",
    }


def build(core, target, csv_path, catalogue):
    z = json.loads(fetch(ORIGIN + DICTIONARY))
    p = json.loads(fetch(ORIGIN + POD))
    if (
        z["metadata"]["license"]["id"] != "cc-by-4.0"
        or p["metadata"]["license"]["id"] != "cc-by-4.0"
    ):
        raise ValueError("Review changed source rights before compiling")
    raw = artifact(z, "mxp_to_json.json")
    manifest_bytes = artifact(p, "manifest.json")
    m = json.loads(manifest_bytes)
    file = next(f for f in m["files"] if f["role"] == "public-structured-core")
    if digest(core) != file["decodedSha256"]:
        raise ValueError(
            "The supplied POD core is not byte-identical to the published public core"
        )
    dictionary = json.loads(
        raw, object_pairs_hook=lambda entries: unique_dictionary(entries)
    )
    sources = {
        "zenodo_dictionary": {
            **reference(z),
            "file": "mxp_to_json.json",
            "file_uri": next(
                f["links"]["self"] for f in z["files"] if f["key"] == "mxp_to_json.json"
            ),
            "sha256": hashlib.sha256(raw).hexdigest(),
        },
        "modavis_pod": {
            **reference(p),
            "file": file["name"],
            "manifest_uri": next(
                f["links"]["self"] for f in p["files"] if f["key"] == "manifest.json"
            ),
            "sha256": file["sha256"],
            "decoded_sha256": file["decodedSha256"],
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "rights_note": file["license"],
        },
    }
    records = defaultdict(list)
    for identifier, url in dictionary.items():
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or parts.hostname != "zenodo.org"
            or not isinstance(identifier, str)
        ):
            raise ValueError("Unexpected legacy dictionary entry")
        records[identifier].append(
            {
                "scheme": "zenodo-json",
                "value": url,
                "uri": url,
                "source": "zenodo_dictionary",
                "evidence": {"key": identifier},
            }
        )
    pod = sqlite3.connect(core.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        for identifier, aid, uri, assertion, row_hash, original_url in pod.execute("""
            select i.identifier_value,i.actor_mdvs_id,a.canonical_uri,i.identifier_mdvs_id,i.row_sha256,i.identifier_url from actor_external_identifier i
            join actor a on a.mdvs_id=i.actor_mdvs_id where i.scheme_code='extidtype:musixplora'
            order by i.identifier_value,i.actor_mdvs_id,i.identifier_mdvs_id"""):
            if (
                not aid
                or not uri.startswith("https://w3id.org/modavis/entity/")
                or not re.fullmatch("[0-9a-f]{64}", row_hash)
            ):
                raise ValueError("Unexpected POD actor identity")
            records[identifier].append(
                {
                    "scheme": "modavis-actor",
                    "value": aid,
                    "uri": uri,
                    "source": "modavis_pod",
                    "evidence": {
                        "assertion": assertion,
                        "row_sha256": row_hash,
                        "source_uri": original_url,
                    },
                }
            )
    finally:
        pod.close()
    repo = sqlite3.connect(
        catalogue.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
    )
    try:
        ids = {r[0] for r in repo.execute("select id from entities")}
    finally:
        repo.close()
    counts = Counter(x["source"] for r in records.values() for x in r)
    counts["native_ids"] = len(records)
    counts["in_both_sources"] = sum(
        len({a["source"] for a in rows}) == 2 for rows in records.values()
    )
    counts["unmatched_native_ids"] = len(records.keys() - ids)
    counts["multiple_values_in_one_scheme"] = sum(
        any(n > 1 for n in Counter(x["scheme"] for x in rows).values())
        for rows in records.values()
    )
    json_bytes = lambda obj: json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    version = (
        "xc-"
        + hashlib.sha256(
            json_bytes({"sources": sources, "records": records})
        ).hexdigest()[:20]
    )
    content = {
        "version": version,
        "retrieved_on": datetime.now(timezone.utc).date().isoformat(),
        "sources": sources,
        "counts": dict(counts),
        "records": records,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(json_bytes(content) + b"\n")
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with (
        csv_path.open("wb") as raw_file,
        gzip.GzipFile(
            filename="", fileobj=raw_file, mode="wb", mtime=0, compresslevel=6
        ) as compressed,
        io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text,
    ):
        writer = csv.writer(text)
        writer.writerow(
            [
                "original_id",
                "target_scheme",
                "target_value",
                "target_uri",
                "source",
                "source_doi",
                "source_license",
                "source_evidence",
                "concordance_version",
            ]
        )
        for identifier, rows in sorted(records.items()):
            for r in rows:
                src = sources[r["source"]]
                writer.writerow(
                    [
                        identifier,
                        r["scheme"],
                        r["value"],
                        r["uri"],
                        r["source"],
                        src["doi"],
                        src["license"],
                        json_bytes(r["evidence"]).decode(),
                        version,
                    ]
                )
    print(
        json.dumps(
            {
                "version": version,
                "counts": counts,
                "json_bytes": target.stat().st_size,
                "json_sha256": digest(target),
                "csv_bytes": csv_path.stat().st_size,
                "csv_sha256": digest(csv_path),
            },
            sort_keys=True,
        )
    )


def unique_dictionary(entries):
    result = {}
    for key, value in entries:
        if key in result:
            raise ValueError("Duplicate dictionary entry: " + key)
        result[key] = value
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pod-core", type=Path, required=True)
    p.add_argument("--catalogue", type=Path, required=True)
    p.add_argument("--json", type=Path, required=True)
    p.add_argument("--csv", type=Path, required=True)
    o = p.parse_args()
    build(o.pod_core, o.json, o.csv, o.catalogue)
