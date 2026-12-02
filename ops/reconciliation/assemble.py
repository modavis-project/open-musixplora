"""Combine independent, accepted evidence; preserve the issued concordance and source IDs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit


REGISTER_DOMAINS = {
    "place-official-austrian-register": ("statistik.at", "gv.at"),
    "place-official-swiss-register": ("admin.ch",),
    "place-us-census-boundary": ("census.gov",),
    "place-austrian-register-and-boundary": ("statistik.at", "gv.at"),
    "place-swiss-register-and-boundary": ("admin.ch",),
    "place-official-german-register": ("statistikportal.de", "geodatenzentrum.de", "bkg.bund.de"),
    "place-official-italian-municipality-register": ("istat.it",),
    "place-us-census-verified-area-views": ("census.gov",),
    "place-official-french-register": ("insee.fr", "geo.api.gouv.fr"),
    "place-official-czech-district-register": ("csu.gov.cz", "czso.cz"),
    "place-official-italian-province-register": ("istat.it",),
    "place-official-czech-district-membership": ("csu.gov.cz", "czso.cz"),
    "place-official-italian-province-membership": ("istat.it",),
}


def read(path):
    if not path:
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique(rows):
    by_id = {}
    for row in rows:
        key = row["source_id"]
        if key in by_id:
            raise ValueError(f"Duplicate assignment {key}")
        by_id[key] = row
    return by_id


def register_links(places, paths, contested):
    """Add documented destinations and replace an enclosing link only with the place's own area."""
    counts = Counter()
    owners = {r["target_id"]: key for key, r in places.items() if r["relation"] != "enclosing-area"}
    for key, row in places.items():
        for view in row.get("additional_area_views", []):
            if owners.setdefault(view["target_id"], key) != key:
                raise ValueError(f"Existing secondary area already belongs to a different source: {key}")
    candidates = unique(r for path in paths for r in read(path))
    # A containing area is eligible only after its own source-to-POD assignment was checked.
    for sid, row in sorted(candidates.items(), key=lambda item: item[1]["relation"] == "enclosing-area"):
        method = row["method"]
        evidence = row["evidence"]
        hosts = {(urlsplit(url).hostname or "").casefold() for url in evidence if url.startswith("https://")}
        domains = REGISTER_DOMAINS.get(method, ())
        has_authority = any(host == d or host.endswith("." + d) for host in hosts for d in domains)
        membership = method.endswith("-membership")
        expected = "enclosing-area" if membership else "geographic-context"
        if (row["source_type"] != "Place" or row["relation"] != expected or
                not row["target_id"].startswith("locadmin:") or not has_authority or
                "musixplora.modavis.org" not in hosts or len(set(evidence)) < 3 or sid in contested):
            raise ValueError(f"Incomplete or conflicting register evidence for {sid}")
        old = places.get(sid)
        target = row["target_id"]
        owner = owners.get(target)
        if membership:
            parent_urls = {f"https://musixplora.modavis.org/version/1/{prefix}/{owner}"
                           for prefix in ("id", "api/v1/entities")}
            if (not owner or owner == sid or owner in contested or places[owner]["target_id"] != target
                    or not parent_urls.intersection(evidence) or old):
                raise ValueError(f"Unverified or competing enclosing-area assignment for {sid}")
            places[sid] = row
            counts["new_enclosing"] += 1
            continue
        area_ids = [target, *(view["target_id"] for view in row.get("additional_area_views", []))]
        if len(set(area_ids)) != len(area_ids):
            raise ValueError(f"Duplicate primary or secondary registered area for {sid}")
        for area_id in area_ids:
            if area_id in owners and owners[area_id] != sid:
                raise ValueError(f"Different records claim the same registered area: {sid} and {owners[area_id]}")
        if old is not None and old["relation"] != "enclosing-area":
            if old["target_id"] != target or old.get("additional_area_views", []) != row.get("additional_area_views", []):
                raise ValueError(f"Two distinct same-level assignments for {sid}")
            counts["corroborated"] += 1
            continue
        places[sid] = row
        for area_id in area_ids:
            owners[area_id] = sid
        counts["upgraded_enclosing" if old else "new_place"] += 1
    return counts


def main(args):
    legacy = json.loads(args.legacy.read_bytes())["records"]
    if sha(args.legacy) != "b376053a1bb99bed67a23d5076b1863894ed88f2686d557a3a5ed6d7f7b20b92":
        raise ValueError("Original concordance changed")
    old = {(sid, x["value"]) for sid,items in legacy.items() for x in items if x["scheme"]=="modavis-actor"}
    people = unique(read(args.people))
    if old != {(sid,x["target_id"]) for sid,x in people.items() if x["method"]=="pod-original-identifier"}:
        raise ValueError("Original MODAVIS assertions not fully preserved")
    known = {x["target_id"] for x in people.values()}
    for path in args.documented:
        for sid, x in unique(read(path)).items():
            if sid in people or x["target_id"] in known or x["source_type"]!="Person" or x["relation"]!="identity" or len(x["evidence"])<3:
                raise ValueError(f"Conflicting or incomplete documentary evidence for {sid}")
            people[sid] = x
            known.add(x["target_id"])

    places = unique(read(args.places))
    geo = unique(read(args.geonames))
    direct = {sid:x["target_id"] for sid,x in places.items() if x["relation"]!="enclosing-area"}
    owners = {v:k for k,v in direct.items()}
    if len(owners) != len(direct):
        raise ValueError("Conflicting direct place assignments")
    notes = []
    metrics = Counter()
    held = set()
    scope = unique(read(args.scope))
    for sid, x in geo.items():
        tid = x["target_id"]
        if x["method"] not in {"geonames-id-admin-and-nearby-site","geonames-ags-name-admin-and-nearby-site"} or x["relation"]!="geographic-context" or x["source_type"]!="Place":
            raise ValueError("Unexpected gazetteer attribution")
        if direct.get(sid)==tid:
            metrics["corroborated"]+=1
        elif sid in direct or tid in owners:
            checked = scope.get(sid)
            if checked and checked["accept"]==direct.get(sid) and checked["reject"]==tid and tid not in owners:
                places[sid] = {**places[sid],"method":"documented-municipal-scope",
                               "evidence":[*places[sid]["evidence"], *checked["evidence"]]}
                del scope[sid]
                metrics["documented_scope_conflict_resolved"]+=1
                continue
            notes.append({"source_id":sid,"source_target":direct.get(sid),"gazetteer_target":tid,"other_owner":owners.get(tid)})
            held.update(key for key in (sid, owners.get(tid)) if key)
        else:
            metrics["replaces_enclosing" if sid in places else "new_place"]+=1
            places[sid]=x
    if scope:
        raise ValueError(f"Stale place scope decisions: {sorted(scope)}")
    for sid in held:
        places.pop(sid, None)
    if held:
        # A child cannot retain an area link whose parent proof was withdrawn.
        for sid,row in list(places.items()):
            if row["relation"]!="enclosing-area":
                continue
            parent_ids = {unquote(s.rsplit("/",1)[1]) for s in row["evidence"]
                          if s.startswith("https://musixplora.modavis.org/version/1/api/v1/entities/")}
            if parent_ids & held:
                del places[sid]
                metrics["dependent_enclosing_withheld"]+=1
    qualifications = getattr(args, "person_qualifications", None)
    external = getattr(args, "external_authority_qualifications", None)
    for path, field in ((qualifications, "qualification"), (external, "authority_qualifications")):
        for sid, item in unique(read(path)).items():
            row = people.get(sid, {})
            if (set(item) != {"source_id", "target_id", field} or
                    row.get("method") != "pod-original-identifier" or item["target_id"] != row["target_id"]):
                raise ValueError(f"{field} does not match an inherited identifier: {sid}")
            row[field] = item[field]
    registers = register_links(places, args.register, held)
    all_rows = unique([*people.values(),*places.values()])
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    file = args.output/"accepted.jsonl"
    with file.open("x", encoding="utf-8") as stream:
        for sid,x in sorted(all_rows.items()):
            stream.write(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n")
    receipt = {"edition":"ed-3d4263b7e07af35d2133","pod":"1.6.0","original_person_links":len(old),
             "documentary_additions":len(people)-len(old),"places":len(places),"total":len(all_rows),
             "geonames":dict(metrics),"conflict_sources_held":len(held),
             "relations":dict(Counter(x["relation"] for x in all_rows.values())),
             "methods":dict(Counter(x["method"] for x in all_rows.values())),
             **({"official_register_updates":dict(registers)} if args.register else {}),
             **({"qualified_inherited_identifiers":sum("qualification" in r for r in people.values())} if qualifications else {}),
             **({"persons_with_external_notes": sum("authority_qualifications" in r for r in people.values())} if external else {}),
             "inputs":{str(p):sha(p) for p in (args.legacy,args.people,args.places,args.geonames,*([args.scope] if args.scope else []),*args.documented,*args.register,*(p for p in (qualifications, external) if p))},
             "worker_sha256":sha(Path(__file__)), "accepted_sha256":sha(file)}
    (args.output/"conflicts.json").write_text(json.dumps(notes,indent=2)+"\n")
    (args.output/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps(receipt,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("legacy","places","people","geonames","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--scope",type=Path)
    p.add_argument("--person-qualifications",type=Path,help="Reviewed chronology notes keyed to inherited original person identifiers")
    p.add_argument("--external-authority-qualifications", type=Path, help="Reviewed notes on individual external authority references")
    p.add_argument("--documented",action="append",default=[],type=Path)
    p.add_argument("--register", action="append", default=[], type=Path,
                   help="Reviewed same-level areas or documented memberships from an official geographic register")
    main(p.parse_args())
