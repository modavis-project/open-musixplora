"""Corroborate links to a same-locality Navigator area using a published GeoNames ID.

Runs only against frozen public projections. GeoNames CC BY 4.0, www.geonames.org.
This file produces candidates that must also pass the final crosswalk uniqueness check.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import io
import json
import re
from pathlib import Path
import zipfile

from places import distance, fold, keys, point, public_evidence, targets

FILES = {"cities500.zip": "8be9c75e183ad1b3f2c1e3664059584a6de642da1a0541704bf00f619910d4af",
         "admin1CodesASCII.txt": "2e4867f5397acb056ea26377601b57af37cb4c81399770225018e9e439e91ad3",
         "admin2Codes.txt":"e8b40e08b32e441e3ca22e6607b19f37b85c293d02757a4e6aab0cad5d607794"}


def source_places(path):
    selected, holders = {}, defaultdict(set)
    municipal, census_holders = {}, defaultdict(set)
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            doc = json.loads(line)
            p = doc["profile"]
            if p["type"] != "Place":
                continue
            ids = {x["value"] for x in doc["identifiers"] if x.get("scheme") == "GEO"}
            paths = {x["value"].strip(".") for x in doc["identifiers"] if x["scheme"]=="STAT_Dot"}
            raws = {x["value"] for x in doc["identifiers"] if x["scheme"]=="STAT"}
            parts = next(iter(paths)).split(".") if len(paths)==1 else []
            countries = {parts[2]} if len(parts)>=3 else set()
            ags = "".join(parts[3:]) if parts[:3]==["X","A","DE"] else ""
            for authority in ids:
                holders[authority].add(p["id"])
            if re.fullmatch(r"[0-9]{8}",ags):
                census_holders[ags].add(p["id"])
            scopes = [f["value"] for f in p.get("facts", []) if f.get("type")=="place_type" and f.get("value")]
            scope = {fold(word) for val in scopes for word in val.split(",")}
            acceptable = {"stadt","gemeinde","markt","dorf","hauptstadt","landeshauptstadt","universitatsstadt",
                          "metropole","ort","kreisstadt","hafenstadt","city","town","ville"}
            if p["record_status"]!="master" or len(paths)>1 or (scope and not scope.intersection(acceptable)):
                continue
            coords = {xy for fact in p.get("facts", []) if fact["type"]=="coordinates" and
                      (xy:=point(fact.get("latitude"),fact.get("longitude"))) is not None}
            if len(coords)>1:
                continue
            source = (p["id"],p["label"],countries,next(iter(coords),None))
            if len(ids)==1:
                authority = next(iter(ids))
                evidence = [ev for x in doc["identifiers"] if x["scheme"]=="GEO" for ev in public_evidence(x)]
                selected[authority] = (*source,evidence,"geonames-id-admin-and-nearby-site")
            elif not ids and re.fullmatch(r"[0-9]{8}",ags) and raws=={"XADE"+ags} and len(parts[-1])==3:
                evidence=[ev for x in doc["identifiers"] if x["scheme"]=="STAT_Dot" for ev in public_evidence(x)]
                municipal[ags]=(*source,evidence,"geonames-ags-name-admin-and-nearby-site")
    return ({k:v for k,v in selected.items() if len(holders[k])==1},
            {k:v for k,v in municipal.items() if len(census_holders[k])==1})



def admin_names(path):
    mapped = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        code,name,alt,_ = line.split("\t")
        mapped[code] = (name, alt)
    return mapped


def run(args):
    for name,expected in FILES.items():
        with (args.gazetteer / name).open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=expected:
                raise ValueError("Invalid frozen GeoNames extract "+name)
    admin1 = admin_names(args.gazetteer/"admin1CodesASCII.txt")
    admin2 = admin_names(args.gazetteer/"admin2Codes.txt")
    selected, municipal = source_places(args.source)
    areas,_ = targets(str(args.pod), set())
    by_name = defaultdict(set)
    for area in areas.values():
        if area.role in {"municipality","town"} and area.points:
            by_name[fold(area.name)].add(area.id)
    matches = {}
    visited = Counter()
    states = {"01":"Schleswig-Holstein","02":"Hamburg","03":"Niedersachsen","04":"Bremen","05":"Nordrhein-Westfalen",
              "06":"Hessen","07":"Rheinland-Pfalz","08":"Baden-Württemberg","09":"Bayern","10":"Saarland","11":"Berlin",
              "12":"Brandenburg","13":"Mecklenburg-Vorpommern","14":"Sachsen","15":"Sachsen-Anhalt","16":"Thüringen"}
    with zipfile.ZipFile(args.gazetteer/"cities500.zip") as z, z.open("cities500.txt") as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            row = line.rstrip("\n").split("\t")
            gid = row[0]
            if row[6]!="P" or row[7] not in {"PPL","PPLA","PPLA2","PPLA3","PPLA4","PPLC"}:
                continue
            primary = {fold(row[1]),fold(row[2])}
            source = selected.get(gid)
            if source is None and row[8]=="DE":
                source = municipal.get(row[13])
                if source and fold(source[1]) not in primary:
                    source = None
            if source is None:
                continue
            sid, label, countries, source_point, ev, method = source
            visited[sid] += 1
            variants = {fold(n) for n in row[3].split(",") if len(n.strip())>2} | primary
            if fold(label) not in variants or (countries and countries != {row[8]}):
                continue
            origin = (float(row[4]),float(row[5]))
            if source_point and distance(source_point,origin)>5:
                continue
            region = admin1.get(".".join((row[8],row[10])), ())
            if method == "geonames-ags-name-admin-and-nearby-site":
                region = (*region,states.get(row[13][:2],""))
            county = admin2.get(".".join((row[8],row[10],row[11])), ())
            options = []
            for aid in sorted(set().union(*(by_name.get(n,set()) for n in variants))):
                area = areas[aid]
                if area.country_codes != {row[8]}:
                    continue
                regional = any(keys(n,"region") & keys(area.hierarchy.get("region"),"region") for n in region)
                local = any(keys(n,"county") & keys(area.hierarchy.get("county"),"county") for n in county)
                if not (regional or local):
                    continue
                km,witness = min((distance(origin,coord),pid) for coord,pid in area.points.items())
                if km > 2.0 or (source_point and distance(source_point,origin)>2.0):
                    continue
                # A variant is usable on only one side unless the two preferred names agree directly.
                if fold(area.name) not in primary and fold(label) not in primary and fold(area.name)!=fold(label):
                    continue
                options.append((area,witness))
            if len(options)==1:
                area,witness = options[0]
                matches[sid] = {"source_id":sid,"source_type":"Place","target_id":area.id,"target_label":area.name,
                    "relation":"geographic-context","method":method,"navigator_url":area.url(),
                    "evidence":[f"https://musixplora.modavis.org/version/1/api/v1/entities/{sid}", *ev,
                                f"https://www.geonames.org/{gid}/",witness,area.id]}
    count = Counter(r["target_id"] for r in matches.values())
    with args.output.open("x", encoding="utf-8") as f:
        for sid,row in sorted(matches.items()):
            if count[row["target_id"]]==1 and visited[sid]==1:
                print(json.dumps(row,ensure_ascii=False,separators=(",",":")),file=f)
    print("Eligible explicit GeoNames IDs",len(selected),"eligible municipal codes",len(municipal),"unique corroborations",sum(count[row["target_id"]]==1 and visited[sid]==1 for sid,row in matches.items()),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","pod","gazetteer","output"):
        p.add_argument("--"+name,required=True,type=Path)
    run(p.parse_args())
