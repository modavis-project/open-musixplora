"""Write a separate candidate database retaining previously issued original catalogue IDs."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalogue import SECTIONS, part, decoded
from ops.publication import bilingual, read
from ops.scholarly import canonical, database, original_ids


def prepare(previous, candidate, notices, output):
    """Require explicit decisions for first-time withdrawals. Keep earlier notices across editions."""
    if output.exists():
        raise FileExistsError(output)
    previous_number = read(previous / "edition.json")["number"]
    if type(previous_number) is not int or previous_number < 1 or not isinstance(notices, dict):
        raise ValueError("A numbered predecessor and a notice map keyed by exact original ID are required")
    available = original_ids(candidate)
    missing = original_ids(previous) - available
    if not missing or set(notices) - missing:
        raise ValueError("Notices apply only to previously issued, currently missing IDs")
    members = {m["id"]: m for p in read(previous / "public-data" / "place-snapshot.json")["places"].values()
               for group in p["role_groups"] for m in group["members"] if m["catalogue_status"] == "unresolved"}
    rows = []
    with closing(database(previous)) as old, closing(database(candidate)) as new:
        historical = {r[0] for r in new.execute("select id from entities where status='historical_notice'")}
        for ident in sorted(missing):
            existing = old.execute("select type,label,status,profile from entities where id=?", (ident,)).fetchone()
            if existing:
                typ, label, status, raw = existing
            else:
                typ, label, status = members[ident].get("type") or "Entity", members[ident].get("label") or ident, "snapshot_reference"
            if status == "historical_notice" and ident not in notices:
                entry = decoded(raw)["catalogue_history"]
            else:
                decision = notices.get(ident)
                if not isinstance(decision, dict) or decision.get("status") not in ("merged", "withdrawn"):
                    raise ValueError(f"Missing or invalid editorial decision for {ident!r}")
                entry = {"status": decision["status"], "reason": bilingual(decision.get("reason")),
                         "previous": f"/version/{previous_number}/id/" + part(ident)}
                if decision["status"] == "merged":
                    replacement = decision.get("replacement_id")
                    if replacement not in available or replacement in historical:
                        raise ValueError(f"Merge target for {ident!r} must resolve to an active catalogue record")
                    entry["replacement"] = "/id/" + part(replacement)
                elif "replacement_id" in decision:
                    raise ValueError("A withdrawal cannot specify a merge target")
            profile = {"id": ident, "type": typ, "label": label, "catalogue_history": entry,
                       **{f"{section}_count": 0 for section in SECTIONS}}
            rows.append((ident, typ, label, "historical_notice", zlib.compress(canonical(profile))))
        with tempfile.TemporaryDirectory(dir=output.parent, prefix=".retain-ids-") as directory:
            staged = Path(directory) / "catalogue.sqlite"
            with closing(sqlite3.connect(staged)) as out:
                new.backup(out)
                meta = dict(out.execute("select key,value from meta"))
                out.executemany("insert into entities values (?,?,?,?,?)", rows)
                count = out.execute("select count(*) from entities").fetchone()[0]
                total = out.execute("select count(*) from entities where status='historical_notice'").fetchone()[0]
                changes = {"entities": str(count), "historical_notice": str(total)}
                if "coverage" in meta:
                    coverage = json.loads(meta["coverage"])
                    coverage["public"].update(entities=count, historical_notice=total)
                    changes["coverage"] = canonical(coverage).decode()
                seed = hashlib.sha256(canonical(["catalogue-history-v1", meta["release"]]))
                for row in rows:
                    seed.update(canonical(decoded(row[-1])) + b"\n")
                changes["release"] = "mxp-" + seed.hexdigest()[:16]
                out.executemany("insert or replace into meta values (?,?)", changes.items())
                out.commit()
                if out.execute("pragma quick_check").fetchone()[0] != "ok":
                    raise ValueError("Candidate database failed integrity verification")
            os.link(staged, output)
    return len(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("previous", type=Path, help="Previous numbered edition directory")
    p.add_argument("candidate", type=Path, help="Fresh candidate with catalogue.sqlite and public-data/place-snapshot.json")
    p.add_argument("notices", type=Path, help="JSON mapping, keyed by missing original ID")
    p.add_argument("output", type=Path, help="New database path, used for subsequent discovery index and exports")
    args = p.parse_args()
    print("Retained original IDs:", prepare(args.previous, args.candidate, read(args.notices), args.output))
