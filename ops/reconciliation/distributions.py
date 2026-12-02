"""Lossless supplementary CSV and Web Annotation JSON-LD distributions from the signed-off crosswalk."""
import argparse
import csv
from contextlib import contextmanager
import gzip
import hashlib
import io
import json
from pathlib import Path
import tempfile
from urllib.parse import quote

CTX = {"oa": "http://www.w3.org/ns/oa#", "dcterms": "http://purl.org/dc/terms/",
       "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#", "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
       "foaf":"http://xmlns.com/foaf/0.1/"}


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def compact(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False)


@contextmanager
def gz(path):
    with path.open("xb") as file, gzip.GzipFile(filename="",fileobj=file,mode="wb",mtime=0,compresslevel=6) as compressed, io.TextIOWrapper(compressed,encoding="utf-8",newline="") as out:
        yield out


CSV_FIELDS = ("source_id", "source_type", "relation", "target_id", "target_label", "navigator_url", "w3id", "method", "evidence_json")


OPTIONAL_FIELDS = ("qualification", "authority_qualifications", "additional_area_views", "person_profile")


def csv_fields(records):
    present = {key for group in records.values() for row in group for key in OPTIONAL_FIELDS if key in row}
    return CSV_FIELDS + tuple(key + "_json" for key in OPTIONAL_FIELDS if key in present)


def csv_record(source_id, row, fields=CSV_FIELDS):
    record = {**{field: row.get(field) or "" for field in CSV_FIELDS},
              "source_id": source_id, "evidence_json": compact(row["evidence"])}
    for key in OPTIONAL_FIELDS:
        if key + "_json" in fields:
            record[key + "_json"] = compact(row[key]) if key in row else ""
    return record


def annotation(sid, row):
    subject = "https://musixplora.modavis.org/version/1/id/"+quote(sid,safe="")
    result = {"@type":"oa:Annotation","oa:motivatedBy":{"@id":"oa:linking"},
            "oa:hasTarget":{"@id":subject},"dcterms:type":row["relation"],"dcterms:description":row["method"],
            "dcterms:subject":row["source_type"],"dcterms:identifier":sid,
            "oa:hasBody":{"@type":"oa:SpecificResource","oa:hasSource":{"@id":row.get("w3id") or row["navigator_url"]},
                          "dcterms:identifier":row["target_id"],"rdfs:label":row["target_label"],
                          "foaf:page":{"@id":row["navigator_url"]}},
            "dcterms:source":[{"@id":e} if e.startswith("https://") else e for e in row["evidence"]]}
    if q := row.get("qualification"):
        result["rdfs:comment"] = [{"@language":lang,"@value":q["note"][lang]} for lang in ("de","en")]
        result["dcterms:references"] = [{"@id":q["assessment"]},{"@id":q["authority"]}]
        result["rdf:value"] = {"@type":"@json","@value":q}
    if notes := row.get("authority_qualifications"):
        result["dcterms:relation"] = [
            {"@type": "oa:TextualBody", "dcterms:subject": {"@id": note["authority"]},
             "dcterms:type": note["code"], "dcterms:references": [{"@id": url} for url in note["references"]],
             "rdfs:comment": [{"@language": lang, "@value": note["note"][lang]} for lang in ("de", "en")],
             "rdf:value": {"@type": "@json", "@value": note}}
            for note in notes
        ]
    if views := row.get("additional_area_views"):
        result["dcterms:relation"] = [
            {"@type": "oa:SpecificResource", "oa:hasSource": {"@id": view["navigator_url"]},
             "dcterms:identifier": view["target_id"], "rdfs:label": view["target_label"]}
            for view in views
        ]
    if profile := row.get("person_profile"):
        result.setdefault("dcterms:relation", []).append({
            "@type": "oa:SpecificResource", "dcterms:type": "person-profile",
            "oa:hasSource": {"@id": profile["w3id"]}, "foaf:page": {"@id": profile["navigator_url"]},
            "dcterms:identifier": profile["target_id"], "rdfs:label": profile["target_label"],
            "dcterms:description": profile["method"],
            "dcterms:source": [{"@id": ref} if ref.startswith("https://") else ref for ref in profile["evidence"]],
        })
    return result


def build(manifest, output):
    info=json.loads(manifest.read_bytes())
    original=manifest.parent/info["file"]
    if sha(original)!=info["sha256"]: raise ValueError("Crosswalk failed its manifest check")
    records=json.loads(original.read_bytes())["records"]
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        dest=Path(temp)/"rows"
        dest.mkdir()
        csv_path=dest/(info["version"]+".csv.gz")
        graph=dest/(info["version"]+".jsonld.gz")
        with gz(csv_path) as c,gz(graph) as g:
            fields = csv_fields(records)
            wr=csv.DictWriter(c,fieldnames=fields,lineterminator="\n")
            wr.writeheader()
            g.write('{"@context":'+compact(CTX)+',"@graph":[')
            count=0
            for key,rows in sorted(records.items()):
                for row in rows:
                    wr.writerow(csv_record(key,row,fields))
                    if count: g.write(",")
                    g.write(compact(annotation(key,row)))
                    count+=1
            g.write("]}\n")
        with gzip.open(csv_path,"rt",encoding="utf-8",newline="") as f:
            n=0
            for row in csv.DictReader(f):
                expected=next(r for r in records[row["source_id"]] if r["target_id"]==row["target_id"])
                if row != csv_record(row["source_id"], expected, fields):
                    raise ValueError("CSV round trip failed")
                n+=1
            if n!=count: raise ValueError("CSV count mismatch")
        with gzip.open(graph,"rt",encoding="utf-8") as f:
            obj=json.load(f)
        if len(obj["@graph"])!=count or sum(info["counts"].values())!=count:
            raise ValueError("Annotation coverage mismatch")
        for a in obj["@graph"]:
            sid=a["dcterms:identifier"];tid=a["oa:hasBody"]["dcterms:identifier"]
            expected=next(r for r in records[sid] if r["target_id"]==tid)
            if a!=annotation(sid,expected):raise ValueError("Annotation round trip failed")
        receipt={"crosswalk":info["version"],"native_crosswalk_sha256":info["sha256"],"edition":info["edition"],"pod":info["pod"],
                 **({"register_sources":info["register_sources"]} if "register_sources" in info else {}),
                 "count":count,"files":[{"name":p.name,"bytes":p.stat().st_size,"sha256":sha(p)} for p in (csv_path,graph)]}
        (dest/"distributions.json").write_text(json.dumps(receipt,indent=2)+"\n")
        if output.exists(): raise FileExistsError(output)
        dest.rename(output)
    print(json.dumps(receipt,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    build(a.manifest,a.output)
