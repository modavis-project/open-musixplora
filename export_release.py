"""Prepare checksum-verified downloads from one sealed public catalogue."""
import argparse
import contextlib
import csv
import gzip
import hashlib
import io
import json
import os
from itertools import groupby
from pathlib import Path
import shutil
import tempfile
import zipfile

from catalogue import ORIGIN, SECTIONS, decoded, opened, part, public_id
from graph import BASE
from vocabulary import enrich
from release_stream import compact, describe, digest, records

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
SCHEMA = "https://schema.org/"
SKOS = "http://www.w3.org/2004/02/skos/core#"
PROV = "http://www.w3.org/ns/prov#wasDerivedFrom"
RIGHTS = "The catalogue metadata and descriptive text are cleared for public bulk redistribution. Individual media licences and credits apply to their own resources. Third-party media, embedded third-party works and restricted administrative material are excluded. This edition grants no blanket Creative Commons licence."
STATIC_FILES = ("static_mirror.py","release_stream.py","catalogue.py","public_identifiers.py","scholarship.py","views.py","navigator_links.py","legal_notices.py","vocabulary.py","editions.py","vocabulary-data.json","web/site.css","web/navigator-geographic-sources.json")
HEADERS = {
 "entities":("id","type","label","record_status","canonical_url"),
 "catalogue_history":("entry_id","status","reason_de","reason_en","previous_record","replacement_record"),
 "relationships":("entry_id","sequence","subject_id","object_id","type","direction","role","source_role","concept_id","term_status","evidence_json","record_json"),
 "identifiers":("entry_id","sequence","scheme","value","uri","evidence_json","record_json"),
 "statements":("entry_id","sequence","category","type","value","concept_id","evidence_json","record_json"),
 "evidence":("entry_id","sequence","evidence_id","collection","source_row"),
 "evidence_records":("evidence_id","collection","source_row","source_file_sha256","source_row_sha256"),
 "vocabulary":("id","scheme","source_code","german","english","translation_status","record_json"),
}
LANG_TYPES={"Person":"Person","Place":"Place","Organization":"Organization","Event":"Event","Resource":"CreativeWork","Sound":"AudioObject","Object":"Thing","Entity":"Thing"}


@contextlib.contextmanager
def gz_text(path,level=2):
    with open(path,"wb") as target, gzip.GzipFile(filename="",mode="wb",fileobj=target,mtime=0,compresslevel=level) as compressed, io.TextIOWrapper(compressed,encoding="utf-8",newline="") as out:
        yield out


def zip_entry(z,name,source):
    info=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
    info.compress_type=zipfile.ZIP_DEFLATED
    info.external_attr=0o100644<<16
    info._compresslevel=2
    with z.open(info,"w",force_zip64=True) as member:
        shutil.copyfileobj(source,member,length=1024*1024)


def uri(value):
    return "<"+value+">"


def literal(text):
    return json.dumps(str(text),ensure_ascii=False)


def triple(subject,predicate,value):
    return uri(subject)+" "+uri(predicate)+" "+value+" .\n"


def triples_for_profile(profile):
    record=public_id(profile["id"])
    result = (triple(record,RDF_TYPE,uri(SCHEMA+LANG_TYPES.get(profile["type"],"Thing")))
            +triple(record,SCHEMA+"name",literal(profile["label"]))
            +triple(record,SCHEMA+"identifier",literal(profile["id"]))
            +triple(record,BASE+"recordStatus",literal(profile["record_status"])))
    if history := profile.get("catalogue_history"):
        result += triple(record,BASE+"catalogueHistoryStatus",literal(history["status"]))
        result += triple(record,"http://www.w3.org/2000/01/rdf-schema#seeAlso",uri(ORIGIN+history["previous"]))
        for lang, text in history["reason"].items():
            result += triple(record,SCHEMA+"description",literal(text)+"@"+lang)
        if history.get("replacement"):
            result += triple(record,"http://purl.org/dc/terms/isReplacedBy",uri(ORIGIN+history["replacement"]))
    return result


def triples_for_relation(entity_id,seq,row):
    sid=row["subject"]["id"];oid=row["object"]["id"]
    evidence=row.get("evidence",[])
    key=hashlib.sha256(compact([sid,oid,row["type"],evidence[0] if evidence else [entity_id,seq]]).encode()).hexdigest()
    subject=ORIGIN+"/.well-known/genid/relationship/"+key
    view=subject+"/view/"+part(entity_id)
    parts=[triple(subject,RDF_TYPE,uri(BASE+"Relationship")),
           *(triple(subject,BASE+name,uri(public_id(row[name]["id"]))) if row[name].get("url")
             else triple(subject,BASE+"unresolved"+name.title(),literal(row[name]["id"])) for name in ("subject","object")),
           triple(subject,BASE+"relationshipType",literal(row["type"])),triple(subject,BASE+"view",uri(view)),
           triple(view,BASE+"entry",uri(public_id(entity_id))),triple(view,BASE+"direction",literal(row["direction"]))]
    for ref in evidence:parts.append(triple(subject,PROV,uri(ORIGIN+ref)))
    if c:=row.get("controlled_term",{}).get("id"):parts.append(triple(subject,BASE+"concept",uri(ORIGIN+c)))
    if c:=row.get("role_term",{}).get("id"):parts.append(triple(view,BASE+"role",uri(ORIGIN+c)))
    if role:=row.get("source_role") or row.get("role"):parts.append(triple(view,BASE+"sourceRole",literal(role)))
    if status:=row.get("term_status"):parts.append(triple(subject,BASE+"termStatus",literal(status)))
    for k,v in row.get("source_term",{}).items():parts.append(triple(subject,BASE+"sourceTerm"+k.title(),literal(v)))
    return "".join(parts)


def triples_for_concept(c):
    subject=ORIGIN+c["id"]
    text=triple(subject,RDF_TYPE,uri(SKOS+"Concept"))
    text+=triple(subject,SKOS+"inScheme",uri(ORIGIN+"/vocab/"+part(c["scheme"])))
    if c.get("code"):text+=triple(subject,SKOS+"notation",literal(c["code"]))
    for lang,val in c["labels"].items():text+=triple(subject,SKOS+"prefLabel",literal(val)+"@"+lang)
    for lang,values in c.get("aliases",{}).items():
        for v in values:text+=triple(subject,SKOS+"altLabel",literal(v)+"@"+lang)
    return text


def tabulate(profile,sections,writers,graph):
    eid=profile["id"]
    writers["entities"].writerow([eid,profile["type"],profile["label"],profile["record_status"],profile["url"]])
    if history := profile.get("catalogue_history"):
        writers["catalogue_history"].writerow([eid, history["status"], history["reason"]["de"], history["reason"]["en"],
                                             ORIGIN+history["previous"], ORIGIN+history["replacement"] if "replacement" in history else ""])
    graph.write(triples_for_profile(profile))
    for kind,items in sections.items():
        for seq,row in enumerate(items):
            pre=[eid,seq]
            if kind=="evidence":
                writers[kind].writerow(pre+[row.get("id"),row.get("collection"),row.get("source_row")]);continue
            full=compact(row);ev=compact(row.get("evidence",[]));concept=row.get("controlled_term",{}).get("id")
            if kind=="relationships":
                graph.write(triples_for_relation(eid,seq,row))
                vals=[row["subject"]["id"],row["object"]["id"],row["type"],row["direction"],row.get("role"),row.get("source_role"),concept,row.get("term_status"),ev,full]
            elif kind=="identifiers":vals=[row.get("scheme"),row.get("value"),row.get("uri"),ev,full]
            else:
                val=row.get("value",row.get("source_value"))
                vals=[row.get("category"),row.get("type"),compact(val) if isinstance(val,(dict,list)) else val,concept,ev,full]
            writers[kind].writerow(pre+vals)


def descriptions(release):
    return f"""openMusiXplora — edition {release}
Data scope: all public projections of the retained musiXplora catalogue in this edition, including reference-only IDs, original and translated classification labels, source-oriented relationships, external identifiers, source locators and historical wording. This is a versioned snapshot of the preserved catalogue. The original retrieval date is unknown. No Zenodo accession or DOI is claimed.

{RIGHTS}

catalogue.jsonl.gz contains one UTF-8 JSON object per original ID. profile is the compact API view. relationships, identifiers, statements and evidence contain the entire corresponding collection in original API order; positions start at zero. Keep IDs and code strings exact, including case, spaces and trailing punctuation. catalogue-csv.zip contains related UTF-8 CSV tables. Use entry_id and sequence to join ordered collections. record_json retains nested fields that do not fit flat columns. The evidence_records table supplies file and row SHA-256 values. evidence.jsonl.gz supplies the same checksums for JSON users. The recorded row number is zero-based. Item titles, names and F34 historical terms retain the source wording. A missing English label indicates a pending translation.

catalogue.sqlite.gz is a gzip-compressed read-only SQLite database. Decompress before opening. Profiles and item bodies use standard zlib-compressed UTF-8 JSON. Query the vocabulary table for this edition’s exact dictionary. The static mirror kit supplies a standard-library renderer for the database. vocabulary.json gives all public concept records separately. relationships.nt.gz is RDF 1.1 N-Triples for every entity, relationship and vocabulary concept. A relationship has subject and object in original source order, evidence and endpoint-specific views with direction. RDF consumers can treat repeated RDF statements as a set. The graph covers identities, relationships and meanings of terms; the JSONL and CSV also contain additional descriptive statements, concordances and evidence checksums.

For archival verification, check SHA256SUMS first. A new edition has a different release value. Record rights and attribution separately for photographs, recordings and other linked works. Source scans and recordings are available only where explicitly linked and documented. F34 remains as recorded, in its historical language.
"""


def run(root):
    target=root/"downloads"
    if target.exists():
        raise FileExistsError(f"A downloads directory already exists at {target}; use a fresh output location")
    with tempfile.TemporaryDirectory(prefix=".downloads-",dir=root) as td:
        work=Path(td);out=work/"output";out.mkdir();raw=work/"csv";raw.mkdir()
        names={};counts={k:0 for k in ("entities",*SECTIONS)}
        def register(name,fmt,scope):
            names[name]=(fmt,scope)
        with opened(root/"catalogue.sqlite") as db:
            meta=describe(db);release=meta["release"]
            with contextlib.ExitStack() as stack:
                writers={}
                for kind,cols in HEADERS.items():
                    handle=stack.enter_context((raw/(kind+".csv")).open("w",encoding="utf-8",newline=""))
                    writers[kind]=csv.writer(handle);writers[kind].writerow(cols)
                catalogue=stack.enter_context(gz_text(out/"catalogue.jsonl.gz"))
                rdf=stack.enter_context(gz_text(out/"relationships.nt.gz"))
                locators=stack.enter_context(gz_text(out/"evidence.jsonl.gz"))
                for profile,sections in records(db,release):
                    catalogue.write(compact({"profile":profile,**sections})+"\n")
                    tabulate(profile,sections,writers,rdf);counts["entities"]+=1
                    for kind in SECTIONS:counts[kind]+=len(sections[kind])
                    if counts["entities"]%25000==0:print(f'Exported {counts["entities"]:,} entities',flush=True)
                dictionaries={token:(category,sha) for token,category,sha in db.execute("select token,category,source_sha256 from evidence_catalogue")}
                distinct_evidence_rows = 0
                for key,rowhash in db.execute("select id,row_sha256 from evidence_records order by id"):
                    distinct_evidence_rows += 1
                    token,n=key.split("-");category,sha=dictionaries[token]
                    row=(key,category,int(n),sha,rowhash);writers["evidence_records"].writerow(row)
                    locators.write(compact(dict(zip(HEADERS["evidence_records"],row)))+"\n")
                vocab=[decoded(r[0]) for r in db.execute("select body from vocabulary order by id")]
                for c in vocab:
                    writers["vocabulary"].writerow([c["id"],c["scheme"],c.get("code"),c["labels"].get("de"),c["labels"].get("en"),c["translation_status"],compact(c)])
                    rdf.write(triples_for_concept(c))
                (out/"vocabulary.json").write_text(compact(vocab)+"\n",encoding="utf-8")
        with zipfile.ZipFile(out/"catalogue-csv.zip","w",allowZip64=True) as z:
            for fn in sorted(raw.iterdir()):
                with fn.open("rb") as f:zip_entry(z,fn.name,f)
                fn.unlink()
        with (root/"catalogue.sqlite").open("rb") as source,(out/"catalogue.sqlite.gz").open("wb") as fp,gzip.GzipFile(filename="",mode="wb",fileobj=fp,compresslevel=2,mtime=0) as compressed:
            shutil.copyfileobj(source,compressed,length=1024*1024)
        src=Path(__file__).resolve().parent
        with zipfile.ZipFile(out/"static-mirror-kit.zip","w") as z:
            for name in STATIC_FILES+("STATIC_MIRROR.md",):
                with (src/name).open("rb") as fp:zip_entry(z,name,fp)
            companion=root/"companion"/"external-concordance.json"
            if not companion.is_file():
                coverage = json.loads(meta.get("coverage", "{}")).get("public", {})
                if coverage.get("privacy_masked_person_records"):
                    raise ValueError("The privacy-reviewed edition requires its filtered concordance")
                companion=src/"web"/"concordance.json"
            if companion.is_file():
                with companion.open("rb") as f:zip_entry(z,"external-concordance.json",f)
        (out/"README.txt").write_text(descriptions(release),encoding="utf-8")
        metadata={"title":"openMusiXplora","version":release,"languages":["de","en"],"rights":RIGHTS,
                  "source_snapshot":meta.get("source_snapshot"),"coverage":json.loads(meta.get("coverage","{}")),
                  "source_retrieval_date":None,"status":"versioned_snapshot","counts":{**counts, "distinct_evidence_rows": distinct_evidence_rows},
                  "rights_status":"catalogue_metadata_and_descriptive_text_cleared_for_bulk_redistribution","vocabulary_hash":meta.get("vocabulary_hash")}
        (out/"dataset.json").write_text(compact(metadata)+"\n",encoding="utf-8")
        for n,fmt,scope in [
            ("catalogue.jsonl.gz","JSONL/gzip","complete entity profiles and all collections"),
            ("evidence.jsonl.gz","JSONL/gzip","referenced original row and source checksums"),
            ("catalogue-csv.zip","CSV/ZIP","normalised entity, relation, statement, identifier, evidence and vocabulary tables"),
            ("catalogue.sqlite.gz","SQLite/gzip","complete standalone catalogue database"),
            ("relationships.nt.gz","RDF N-Triples/gzip","all entities, bidirectional catalogue views, source-oriented relationships, evidence links and concepts"),
            ("vocabulary.json","JSON","complete multilingual public vocabulary"),
            ("static-mirror-kit.zip","Python/ZIP","offline static archive generator and instructions"),
            ("README.txt","text","field and format guide, provenance and rights"),
            ("dataset.json","JSON","release description, source provenance, scope and rights")]:register(n,fmt,scope)
        manifest={"release":release,"files":[{"name":n,"bytes":(out/n).stat().st_size,"sha256":digest(out/n),"format":fmt,"description":scope} for n,(fmt,scope) in sorted(names.items())]}
        (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        with (out/"SHA256SUMS").open("w",encoding="ascii") as checks:
            for row in manifest["files"]:checks.write(row["sha256"]+"  "+row["name"]+"\n")
            checks.write(digest(out/"manifest.json")+"  manifest.json\n")
        os.replace(out,target)
        print(compact({"release":release,"download_bytes":sum(f.stat().st_size for f in target.iterdir()),"counts":counts}),flush=True)


def build_graph(database,destination):
    """Rebuild only the RDF distribution from its same immutable catalogue."""
    if destination.exists():
        raise FileExistsError(destination)
    counts={"entities":0,"relationship_views":0,"unresolved_references":0}
    with opened(database) as db, gz_text(destination) as out:
        describe(db)
        groups=groupby(db.execute("select entity_id,seq,body from items where kind='relationships' order by entity_id,seq"),lambda r:r[0])
        current=next(groups,None)
        for eid,typ,label,status in db.execute("select id,type,label,status from entities order by id"):
            profile = {"id":eid, "type":typ, "label":label, "record_status":status}
            if status == "historical_notice":
                raw = db.execute("select profile from entities where id=?", (eid,)).fetchone()[0]
                profile["catalogue_history"] = decoded(raw)["catalogue_history"]
            out.write(triples_for_profile(profile))
            counts["entities"] += 1
            if current and current[0]==eid:
                for _,seq,blob in current[1]:
                    row=enrich(decoded(blob))
                    counts["unresolved_references"]+=sum(not row[n].get("url") for n in ("subject","object"))
                    out.write(triples_for_relation(eid,seq,row));counts["relationship_views"]+=1
                current=next(groups,None)
        if current is not None:raise ValueError("Dangling relationship owner")
        for (blob,) in db.execute("select body from vocabulary order by id"):out.write(triples_for_concept(decoded(blob)))
    print(compact(counts),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("root",type=Path)
    parser.add_argument("--graph-only",type=Path,metavar="OUTPUT")
    args=parser.parse_args()
    if args.graph_only:build_graph(args.root/"catalogue.sqlite",args.graph_only)
    else:run(args.root)
