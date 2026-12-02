"""Independently verify bulk formats and the ordinary local links of a static tar."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import html
import io
import json
from pathlib import Path
import posixpath
import re
import sys
import tarfile
from urllib.parse import unquote
import zipfile

from catalogue import SECTIONS, opened
from release_stream import digest


def require(test,label):
    if not test: raise ValueError(label)


def verify_downloads(root):
    folder=root/"downloads"
    manifest=json.loads((folder/"manifest.json").read_bytes())
    checksum_rows={name:sha for sha,name in (line.split("  ",1) for line in (folder/"SHA256SUMS").read_text().splitlines())}
    for f in manifest["files"]:
        path=folder/f["name"]
        require(path.stat().st_size==f["bytes"] and digest(path)==f["sha256"]==checksum_rows[path.name],path.name)
    require(digest(folder/"manifest.json")==checksum_rows["manifest.json"],"manifest digest")
    with (folder/"catalogue.sqlite.gz").open("rb") as stream,gzip.GzipFile(fileobj=stream) as database:
        require(hashlib.file_digest(database,"sha256").hexdigest()==digest(root/"catalogue.sqlite"),"restored SQLite bytes")
    with opened(root/"catalogue.sqlite") as db:
        expected=dict(db.execute("select kind,count(*) from items group by kind"))
        expected.update(entities=db.execute("select count(*) from entities").fetchone()[0],
                        vocabulary=db.execute("select count(*) from vocabulary").fetchone()[0],
                        evidence_records=db.execute("select count(*) from evidence_records").fetchone()[0])
        entity_ids=db.execute("select id from entities order by id")
        totals=Counter()
        with gzip.open(folder/"catalogue.jsonl.gz","rb") as stream:
            for (identifier,),raw in zip(entity_ids,stream,strict=True):
                record=json.loads(raw);require(identifier==record["profile"]["id"],"ordered original identifiers")
                totals["entities"]+=1
                for part in SECTIONS:totals[part]+=len(record[part])
        require(all(totals[k]==expected[k] for k in ("entities",*SECTIONS)),"all JSONL collection totals")
        with gzip.open(folder/"evidence.jsonl.gz","rb") as rows:
            for (identifier,sha),raw in zip(db.execute("select id,row_sha256 from evidence_records order by id"),rows,strict=True):
                r=json.loads(raw)
                require(r["evidence_id"]==identifier and sha==r["source_row_sha256"],"evidence checksum "+identifier)
    csv.field_size_limit(sys.maxsize)
    with zipfile.ZipFile(folder/"catalogue-csv.zip") as z:
        for kind,num in expected.items():
            with z.open(kind+".csv") as f,io.TextIOWrapper(f,encoding="utf-8",newline="") as text:
                require(sum(1 for _ in csv.DictReader(text))==num,"CSV "+kind)
    with gzip.open(folder/"relationships.nt.gz","rb") as f:
        rdft=Counter()
        for line in f:
            if b"rdf-syntax-ns#type>" in line and b"/schema/Relationship>" in line:rdft["relationship_views"]+=1
            if b"<http://www.w3.org/ns/prov#wasDerivedFrom>" in line:rdft["evidence_references"]+=1
            if b"<https://schema.org/identifier>" in line:rdft["entities"]+=1
        require(rdft["relationship_views"]==expected["relationships"] and rdft["entities"]==expected["entities"],"RDF relationships and entities")
    print(json.dumps({"release":manifest["release"],"counts":expected,"rdf":rdft,"compressed_data_bytes":sum(f["bytes"] for f in manifest["files"]),"verified":"all file hashes, restored DB, all CSV and JSONL counts, evidence row hashes, RDF coverage"}),flush=True)


LINKS=re.compile(rb'''(?:href|src)="([^"]+)"''')
def verify_static(archive):
    paths=set();targets=set();files=Counter();observed=Counter();bytes_total=cluster_bytes=0;dirs=set(); cases={};members=0;companion_version=None
    ids=None;odd=None;facts=None;release=None;evidence_bits=defaultdict(bytearray)
    def mark_evidence(key,flag):
        token,sep,n=key.partition("-")
        if not sep or not n.isdecimal():return
        index=int(n);bits=evidence_bits[token]
        if index>=len(bits):bits.extend(bytes(index+1-len(bits)))
        bits[index]|=flag
    def verify_locals(doc,name):
        pending=[doc];folder=posixpath.dirname(name)
        while pending:
            record=pending.pop()
            if isinstance(record,list):
                pending.extend(v for v in record if isinstance(v,(dict,list)))
            elif isinstance(record,dict):
                if loc:=record.get("local_json"):
                    target,sep,fragment=loc.partition("#/")
                    targets.add(posixpath.normpath(posixpath.join(folder,target)))
                    if sep:mark_evidence(fragment,1)
                for loc in record.get("local_evidence",[]):
                    target,sep,fragment=loc.partition("#/")
                    targets.add(posixpath.normpath(posixpath.join(folder,target)))
                    if sep:mark_evidence(fragment,1)
                pending.extend(v for k,v in record.items() if k!="local_evidence" and isinstance(v,(dict,list)))
    # gzip.GzipFile buffers decompressed bytes incrementally. Letting tarfile's
    # streaming adapter decompress multi-megabyte blocks makes each tiny member
    # copy the unused tail and is slow for an archive with 493,000 members.
    with gzip.open(archive,"rb") as stream, tarfile.open(mode="r|",fileobj=stream,bufsize=32*1024) as tar:
        for item in tar:
            name=item.name
            bytes_total+=item.size
            cluster_bytes+=((item.size+4095)//4096)*4096
            d=posixpath.dirname(name)
            while d and d not in dirs:
                dirs.add(d);d=posixpath.dirname(d)
            require(name not in paths,"duplicate static path "+name);paths.add(name)
            tar.members.clear()
            body=tar.extractfile(item).read()
            if len(paths)%100000==0:print(f"Validated {len(paths):,} static files",flush=True)
            if name.endswith(".html"):
                files["html"]+=1
                for ident,target in (("4112964",b'href="https://de.wikipedia.org/wiki/Datei:Abteikirche_Amorbach_2017-10-01e.jpg"'),
                                     ("1002679",b'href="http://www.leipzig.de/"'),("3030119",b'href="https://www.musiconn.de/search?authorid=4507528-1"'),
                                     ("r1297",b'href="https://zenodo.org/api/records/11600707/files/r1297_DE.json/content"'),
                                     ("h2962",b'Rolle von')):
                    if name.startswith("id/"+ident+"/") and target in body:
                        if ident!="4112964" or b"Wikimedia Commons" in body:
                            cases[ident]=True
                for raw in set(LINKS.findall(body)):
                    if raw.startswith((b"#",b"https://",b"http://")):continue
                    dest=html.unescape(raw.decode()).split("#",1)[0].split("?",1)[0]
                    if dest:targets.add(posixpath.normpath(posixpath.join(posixpath.dirname(name),dest)))
            elif name=="release.json":release=json.loads(body)
            elif name=="external-concordance.json":companion_version=json.loads(body)["version"]
            elif name=="exceptional-routes.json":odd=json.loads(body)
            elif name=="id-map.tsv":ids=body.decode().splitlines()[1:]
            elif name.startswith("id/") and name.endswith(".json"):
                files["entity_json"]+=1
                doc=json.loads(body);verify_locals(doc,name)
                if "profile" in doc:
                    files["profiles"]+=1; cs=doc["collections"].values()
                    if doc["profile"].get("external_concordance"):
                        require(doc["profile"]["external_concordance"]["version"]==companion_version,"companion version")
                        members+=1
                    if doc["profile"]["id"]=="a0003":facts=doc
                else:cs=[doc]
                for page in cs:
                    for field in ("next","previous"):
                        loc=page.get(field)
                        if loc:
                            targets.add(posixpath.normpath(posixpath.join(posixpath.dirname(name),loc.split("#",1)[0])))
                    observed[page["collection"]]+=len(page["items"])
            elif name.startswith("e/") and name.endswith(".json"):
                files["evidence_buckets"]+=1
                for key in json.loads(body):mark_evidence(key,2)
            elif name.startswith("v/") and name.endswith(".json"):files["vocabulary"]+=1
    require(all(b.count(1)==0 for b in evidence_bits.values()),"all offline evidence JSON pointers resolve")
    require(ids is not None and odd is not None and release,"static inventory")
    require(not (targets-paths),"missing internal static targets: "+str(sorted(targets-paths)[:6]))
    require(len(ids)==release["entities"]==files["profiles"],"static ID count")
    require(len(set(p.casefold() for p in paths))==len(paths),"case-insensitive filename collision")
    for line in ids:
        ident,loc=line.split("\t");require(loc in paths,"static path for "+repr(ident))
    if facts is not None:
        words=[x.get("value") for x in facts["collections"]["statements"]["items"] if x.get("type")=="historical_occupation_or_title"]
        require("Concert-Meister" in words and "suonador da camera di violoncello" in words,"English/German historical coverage")
    if companion_version:
        require(release["external_concordance"]["version"]==companion_version,"static concordance header")
        require(members==release["external_concordance"]["counts"]["native_ids"],"static concordance membership")
        if release["entities"]>200000:require(len(cases)==5,"real external link, credit and direction checks: "+str(cases))
    print(json.dumps({"release":release["release"],"files":files,"extracted_logical_bytes":bytes_total,"verified_evidence_pointers":sum(b.count(3) for b in evidence_bits.values()),
                      "estimated_file_allocation_4k":cluster_bytes,"directories":len(dirs),"external_link_cases":cases,"concordance_members":members,"all_tar_members":len(paths),"distinct_local_targets":len(targets),
                      "source_id_exceptions":len(odd),"collection_counts":observed,"compressed_bytes":archive.stat().st_size,
                      "sha256":digest(archive),"verified":"every static path/link and pagination target"}),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--release",type=Path);group.add_argument("--static",type=Path);args=p.parse_args()
    if args.release:verify_downloads(args.release)
    else:verify_static(args.static)
