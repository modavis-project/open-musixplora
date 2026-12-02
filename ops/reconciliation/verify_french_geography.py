"""Independently audit historical commune-to-département links against the French government API.

Inputs are read-only snapshots, downloadable from geo.api.gouv.fr/communes?fields=nom,code,codeDepartement
and geo.api.gouv.fr/departements?fields=nom,code. Missing former communes are reported separately.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from places import keys, sources


def verify(catalogue, accepted, communes_file, departments_file):
    src = sources(catalogue, None)
    communes = {row["code"]: row for row in json.loads(communes_file.read_bytes())}
    departments = {row["code"]: row["nom"] for row in json.loads(departments_file.read_bytes())}
    counts = Counter()
    discrepancies = []
    opener = gzip.open if accepted.suffix == ".gz" else open
    with opener(accepted, "rt", encoding="utf-8") as file:
        for line in file:
            item = json.loads(line)
            if item.get("relation") != "enclosing-area":
                continue
            record = src[item["source_id"]]
            if record.country != "FR" or len(record.path) != 6:
                continue
            code = "".join(record.path[-2:])
            current = communes.get(code)
            if current is None or current["codeDepartement"] not in departments:
                counts["no_current_commune_code"] += 1
                continue
            if not (keys(departments[current["codeDepartement"]], "county") & keys(item["target_label"], "county")):
                counts["different_current_department_name"] += 1
                discrepancies.append({"source_id": record.id, "insee_code": code, "target_id": item["target_id"]})
            elif any(keys(current["nom"]) & keys(n) for n in record.primary_names):
                counts["commune_code_name_and_department_agree"] += 1
            else:
                counts["department_agrees_commune_name_differs"] += 1
    return {"counts": counts, "discrepancies": discrepancies,
            "source": "https://geo.api.gouv.fr/decoupage-administratif/communes",
            "communes_sha256": hashlib.sha256(communes_file.read_bytes()).hexdigest(),
            "departments_sha256": hashlib.sha256(departments_file.read_bytes()).hexdigest()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("catalogue", "accepted", "communes", "departments"):
        cli.add_argument("--" + key, required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(verify(args.catalogue, args.accepted, args.communes, args.departments),
                     indent=2, ensure_ascii=False))
