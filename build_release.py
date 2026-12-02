#!/usr/bin/env python3
"""Compile a public catalogue in one transaction from a verified local export and a byte-offset index.

python3 build_release.py --source DIR --index archive.sqlite --target release/catalogue.sqlite
"""

import argparse
import hashlib
import json
import mmap
import os
import shutil
import sqlite3
import tempfile
import zlib
from collections import Counter, defaultdict
from contextlib import ExitStack
from itertools import groupby
from pathlib import Path
from urllib.parse import quote

import public_projection as public
import release_supplement
from release_fields import PRIVATE_PATH, safe_url, text_value
from semantics import VOCABULARY_KEYS, build_vocabulary, project_entity
from vocabulary_release import bind_vocabulary

MIB = 1024**2
GIB = 1024**3
CATEGORIES = {
    "person": "Person record",
    "loci_master": "Place record",
    "casae_master": "Organization record",
    "res_master": "Resource record",
    "catalogus_master": "Media catalogue record",
    "baccae_master": "Object record",
    "ereignis": "Event record",
    "sonus_master": "Sound record",
    "sonus_version": "Recording version",
    "sonus_modulatoren": "Sound modulator",
    "sonus_comment": "Recording quality note",
    "beziehung": "Catalogue relationship",
    "relation": "Catalogue association",
    "properties": "Object property",
    "geteilteDaten": "Shared media association",
    "resolver": "Historical redirection",
    "konkordanz": "Authority concordance",
    "konkordanzBMLO": "Historical authority concordance",
    "casae_definition": "Organization description",
    "baccae_definition": "Object description",
    "catalogus_definition": "Media description",
    "eventa_definition": "Event description",
    "res_definition": "Resource description",
    "loci_name": "Place name",
    "casae_name": "Organization name",
    "vorname": "Given name",
    "name": "Family name",
    "catalogus_titel": "Media title or attribution",
    "baccae_titel": "Object title",
    "res_titel": "Resource title",
    "berufswd": "Music occupation",
    "berufhis": "Historical designation",
    "berufnmu": "Other occupation",
    "casae_gewerbeswd": "Organizational activity",
    "casae_gewerbenmu": "Other organizational activity",
    "sparte": "Sector",
    "konfession": "Religious affiliation in the catalogue",
    "nation": "Nationality in the catalogue",
    "ort": "Place statement",
    "sprache": "Language",
    "quelle": "Source citation",
    "casae_quelle": "Organization source citation",
    "bibtex": "Bibliographic metadata",
    "ybeacon": "External catalogue backlink",
    "bild": "Image reference",
    "artikel": "Article metadata",
    "fehlanzeige": "Recorded catalogue check",
}
GROUP_NAMES = {
    "synbeziehung": "Relationship vocabulary",
    "verbund": "Authority catalogue directory",
    "target": "Authority link configuration",
    "synname": "Family name vocabulary",
    "synvorname": "Given name vocabulary",
    "synort": "Place role vocabulary",
    "synsparte": "Sector vocabulary",
    "synberufswd": "Music occupation vocabulary",
    "synberufnmu": "Occupation vocabulary",
    "synkonfession": "Religious affiliation vocabulary",
    "syngeschlecht": "Sex classification vocabulary",
    "synproperties": "Object property vocabulary",
    "synsprache": "Language vocabulary",
    "loci_synbezeichnung": "Place name vocabulary",
    "synnation": "Nationality vocabulary",
    "casae_synbezeichnung": "Organization name vocabulary",
    "synwerkform": "Work form vocabulary",
    "synmedienformat": "Media format vocabulary",
    "synerschließung": "Cataloguing vocabulary",
    "synanteil": "Contribution vocabulary",
}
SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE entities(id TEXT PRIMARY KEY,type TEXT NOT NULL,label TEXT NOT NULL,status TEXT NOT NULL,profile BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE items(entity_id TEXT,kind TEXT,seq INTEGER,body BLOB NOT NULL,PRIMARY KEY(entity_id,kind,seq)) WITHOUT ROWID;
CREATE TABLE entity_names(entity_id TEXT,name TEXT COLLATE NOCASE,PRIMARY KEY(entity_id,name)) WITHOUT ROWID;
CREATE TABLE authority(entity_id TEXT,scheme TEXT,value TEXT,PRIMARY KEY(entity_id,scheme,value)) WITHOUT ROWID;
CREATE TABLE term_usage(entity_id TEXT,kind TEXT,term TEXT COLLATE NOCASE,PRIMARY KEY(entity_id,kind,term)) WITHOUT ROWID;
CREATE TABLE evidence_catalogue(token TEXT PRIMARY KEY,category TEXT,source_sha256 TEXT,row_count INTEGER) WITHOUT ROWID;
CREATE TABLE evidence_records(id TEXT PRIMARY KEY,row_sha256 TEXT NOT NULL) WITHOUT ROWID;
"""
INDEXES = """
CREATE INDEX entity_name_lookup ON entity_names(name COLLATE NOCASE,entity_id);
CREATE INDEX entity_authority_lookup ON authority(value COLLATE NOCASE,entity_id);
CREATE INDEX entity_term_lookup ON term_usage(term COLLATE NOCASE,entity_id,kind);
CREATE INDEX type_browse ON entities(type,id);
"""


def pack(obj):
    return zlib.compress(
        json.dumps(
            obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode(),
        1,
    )


def resource(identifier):
    return "/api/v1/entities/" + quote(str(identifier), safe="")


def sanitize(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "id" and isinstance(item, str):
                result[key] = item
                continue
            if (
                key == "value"
                and (
                    value.get("type") == "historical_occupation_or_title"
                    or "scheme" in value
                )
                and isinstance(item, str)
                and not PRIVATE_PATH.search(item)
            ):
                result[key] = item
                continue
            if key in ("uri", "urls"):
                if key == "uri":
                    if uri := safe_url(item):
                        result[key] = uri
                else:
                    urls = [url for url in item if safe_url(url)]
                    if urls:
                        result[key] = urls
                continue
            clean = sanitize(item)
            if clean is not None:
                result[key] = clean
        return result
    if isinstance(value, list):
        return [clean for item in value if (clean := sanitize(item)) is not None]
    if isinstance(value, str):
        return text_value(value)
    return value


class SourceArchive:
    def __init__(self, stack, source, index):
        self.index = stack.enter_context(
            sqlite3.connect(index.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        )
        self.index.execute("pragma query_only=ON")
        self.index.execute("pragma cache_size=-32768")
        self.tables = {}
        self.by_name = {}
        self.files = {}
        self.seen = {}
        self.vocab_positions = {}
        self.recording_notes = defaultdict(list)
        snapshot = hashlib.sha256()
        manifest = list(
            self.index.execute(
                "select file_id,name,table_name,bytes,sha256,row_count,visibility from source_file order by name"
            )
        )
        found = {p.name for p in source.glob("*.json")}
        if found != {r[1] for r in manifest}:
            raise ValueError("Source files do not match the frozen index inventory")
        for number, filename, name, size, sha, count, visibility in manifest:
            path = source / filename
            with path.open("rb") as f:
                if (
                    path.stat().st_size != size
                    or hashlib.file_digest(f, "sha256").hexdigest() != sha
                ):
                    raise ValueError("Source/index checksum mismatch: " + filename)
            record = ("musiXplora\0" + filename + "\0" + sha).encode()
            snapshot.update(record)
            if name not in (CATEGORIES | GROUP_NAMES) or visibility == "restricted":
                continue
            token = hashlib.sha256(record).hexdigest()[:24]
            metadata = (number, name, token, sha, count)
            self.tables[number] = metadata
            self.by_name[name] = metadata
            self.seen[name] = bytearray(count)
            if size:
                stream = stack.enter_context(path.open("rb"))
                self.files[number] = stack.enter_context(
                    mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
                )
        self.snapshot = "mxp-" + snapshot.hexdigest()[:16]
        self.counts = {
            "source_files": len(manifest),
            "source_rows": sum(r[5] for r in manifest),
            "restricted_files": sum(r[6] == "restricted" for r in manifest),
            "restricted_rows": sum(r[5] for r in manifest if r[6] == "restricted"),
        }
        tables = {}
        for name in VOCABULARY_KEYS:
            if name not in self.by_name:
                continue
            number = self.by_name[name][0]
            records = []
            for row, start, length in self.index.execute(
                "select row_number,start,length from raw_row where file_id=? order by row_number",
                (number,),
            ):
                data = self.files[number][start : start + length]
                records.append(json.loads(data))
                self.vocab_positions[(name, row)] = (start, length)
            tables[name] = records
        if "sonus_comment" in self.by_name:
            number = self.by_name["sonus_comment"][0]
            for row, start, length in self.index.execute(
                "select row_number,start,length from raw_row where file_id=?", (number,)
            ):
                data = json.loads(self.files[number][start : start + length])
                if data.get("version_hash"):
                    self.recording_notes[data["version_hash"]].append(
                        (row, start, length, data)
                    )
        self.vocabulary = build_vocabulary(tables)
        targets = self.vocabulary.get("target", {}).get("keys", {}).get("Referenz", {})
        for code, rows in targets.items():
            targets[code] = [r for r in rows if r["data"].get("Katalog") == code]

    def groups(self):
        numbers = [str(i) for i, r in self.tables.items() if r[1] in CATEGORIES]
        sql = (
            "select r.entity_id,r.file_id,r.row_number,q.start,q.length from entity_ref r join raw_row q using(file_id,row_number) where r.file_id in ("
            + ",".join(numbers)
            + ") order by r.entity_id,r.file_id,r.row_number,r.field"
        )
        for identifier, rows in groupby(self.index.execute(sql), lambda r: r[0]):
            refs = []
            raw_positions = {}
            prev = None
            for _, number, row, start, length in rows:
                marker = (number, row)
                if marker == prev:
                    continue
                prev = marker
                name = self.tables[number][1]
                data = json.loads(self.files[number][start : start + length])
                if name == "bild" and str(data.get("Nutzerlevel")) != "0":
                    continue
                refs.append({"table": name, "row": row, "data": data})
                raw_positions[(name, row)] = (start, length)
                if name == "sonus_version" and data.get("file_hash"):
                    for note, offset, size, payload in self.recording_notes.get(
                        data["file_hash"], []
                    ):
                        refs.append(
                            {"table": "sonus_comment", "row": note, "data": payload}
                        )
                        raw_positions[("sonus_comment", note)] = (offset, size)
            yield identifier, refs, raw_positions


def collect_usage(statements, relationships):
    usage = set()
    for item in (*statements, *relationships):
        kind = item.get("type") or item.get("category")
        concept = item.get("controlled_term") or {}
        if concept.get("scheme"):
            scheme = concept["scheme"].removeprefix("musixplora:")
            label = concept.get("label")
            if label:
                usage.add((scheme, label))
            if concept.get("code"):
                usage.add((scheme, scheme + "/" + str(concept["code"])))
            if label:
                usage.add(("concept-source:" + scheme, label))
        if kind in (
            "historical_occupation_or_title",
            "organization_activity",
            "place_type",
        ) and (value := item.get("value")):
            usage.add((kind, value))
        if role := item.get("role"):
            usage.add(("relationship_role", role))
            if concept.get("scheme") == "musixplora:relationship-type":
                usage.add(("source-role:" + str(concept.get("code")), role))
        if (role := item.get("source_role")) and item.get("type") == "event_statement":
            usage.add(("event_role", role))
    return sorted(usage)


def entity_rows(index):
    entities = {}
    for identifier, family, title, master in index.execute(
        "select entity_id,family,title,has_master from entity order by entity_id"
    ):
        if identifier in entities:
            raise ValueError("Unresolved original ID collision")
        entities[identifier] = {
            "id": identifier,
            "family": family,
            "title": identifier
            if title == identifier
            else text_value(title) or identifier,
            "has_master": bool(master),
        }
    return entities


def compile_entries(out, arc):
    entities = entity_rows(arc.index)
    groups = iter(arc.groups())
    current = next(groups, None)
    api = "/api/v1/evidence/"
    counts = Counter()
    for pos, (identifier, entity) in enumerate(entities.items(), start=1):
        refs = []
        positions = {}
        if current and current[0] == identifier:
            _, refs, positions = current
            current = next(groups, None)
        emitted = []

        def evidence(source, positions=positions, emitted=emitted):
            key = (source["table"], source["row"])
            number, name, token, _, _ = arc.by_name[key[0]]
            row = key[1]
            record_id = token + "-" + str(row)
            if not arc.seen[name][row]:
                start, length = (
                    positions[key] if key in positions else arc.vocab_positions[key]
                )
                digest = hashlib.sha256(
                    arc.files[number][start : start + length]
                ).hexdigest()
                emitted.append((record_id, digest))
                arc.seen[name][row] = 1
            return api + record_id

        projection = project_entity(entity, refs, entities.get, arc.vocabulary)
        doc = public.entity_document(entity, projection, evidence, resource, "")
        doc.pop("dataset_version", None)
        document = sanitize(doc)
        status = "master" if entity["has_master"] else "reference_only"
        document["status"] = status
        base = resource(identifier)
        document["links"] = {
            "self": base,
            **{
                key: base + "/" + key
                for key in ("relationships", "identifiers", "statements", "evidence")
            },
        }
        rows = public.statement_items(document)
        relationships = sanitize(public.relation_items(projection, evidence, resource))
        identifiers = document.pop("identifiers", [])
        evidence_items = []
        for ref in refs:
            href = evidence(ref)
            evidence_items.append(
                {
                    "id": href[len(api) :],
                    "href": href,
                    "collection": CATEGORIES[ref["table"]],
                    "source_row": ref["row"],
                }
            )
        out.executemany("insert into evidence_records values(?,?)", emitted)
        for kind, items in [
            ("relationships", relationships),
            ("statements", rows),
            ("identifiers", identifiers),
            ("evidence", evidence_items),
        ]:
            out.executemany(
                "insert into items values(?,?,?,?)",
                ((identifier, kind, i, pack(item)) for i, item in enumerate(items)),
            )
            counts[kind] += len(items)
            document[kind + "_count"] = len(items)
        document["identifiers"] = identifiers[:25]
        for name in ("names", "dates", "classifications", "places", "facts"):
            section = document.get(name, [])
            if len(section) > 25:
                document[name + "_count"] = len(section)
                document[name] = section[:25]
        out.execute(
            "insert into entities values(?,?,?,?,?)",
            (identifier, document["type"], document["label"], status, pack(document)),
        )
        names = {document["label"]}
        names.update(
            item["value"]
            for item in rows
            if item.get("category") == "name" and item.get("value")
        )
        names.update(
            item["value"]
            for item in rows
            if item.get("type") == "title" and item.get("value")
        )
        out.executemany(
            "insert or ignore into entity_names values(?,?)",
            ((identifier, n) for n in names),
        )
        out.executemany(
            "insert or ignore into authority values(?,?,?)",
            (
                (identifier, i["scheme"], i["value"])
                for i in identifiers
                if i.get("scheme") and i.get("value")
            ),
        )
        out.executemany(
            "insert or ignore into term_usage values(?,?,?)",
            ((identifier, k, t) for k, t in collect_usage(rows, relationships)),
        )
        counts["entities"] += 1
        counts[status] += 1
        if pos % 5000 == 0:
            print(f"{pos:,}/{len(entities):,} entities", flush=True)
            out.commit()
            assert_capacity(out)
    if current is not None:
        raise ValueError("Source contains an unindexed catalogue identity")
    return counts


def key_value(connection, key, value):
    connection.execute(
        "insert or replace into meta values(?,?)",
        (
            key,
            value
            if isinstance(value, str)
            else json.dumps(value, ensure_ascii=False, sort_keys=True),
        ),
    )


def assert_capacity(out):
    path = out.execute("pragma database_list").fetchone()[2]
    if path and shutil.disk_usage(Path(path).parent).free < GIB:
        raise OSError("Release build has less than 1 GiB of available space")


def build(args):
    outpath = args.target.resolve()
    outpath.parent.mkdir(parents=True, exist_ok=True)
    if outpath.exists():
        raise FileExistsError(f"Refusing to overwrite a published candidate: {outpath}")
    if shutil.disk_usage(outpath.parent).free < 3 * GIB:
        raise OSError("Allow at least 3 GiB of free release workspace")
    fd, tmp = tempfile.mkstemp(
        dir=outpath.parent, prefix="." + outpath.name + ".", suffix=".building"
    )
    os.close(fd)
    try:
        with ExitStack() as stack:
            archive = SourceArchive(stack, args.source.resolve(), args.index)
            print(
                "Validated frozen source bytes against the existing index", flush=True
            )
            out = sqlite3.connect(tmp)
            stack.callback(out.close)
            out.executescript(
                "pragma page_size=4096;pragma journal_mode=OFF;pragma synchronous=OFF;pragma temp_store=MEMORY;pragma cache_size=-65536;"
                + SCHEMA
            )
            out.executemany(
                "insert into evidence_catalogue values(?,?,?,?)",
                (
                    (t, CATEGORIES.get(n) or GROUP_NAMES[n], sha, count)
                    for _, n, t, sha, count in archive.tables.values()
                ),
            )
            counts = compile_entries(out, archive)
            counts.update(release_supplement.apply(out, archive))
            out.executescript(INDEXES)
            vocab_hash, total_concepts, english = bind_vocabulary(out)
            key_value(out, "vocabulary_hash", vocab_hash)
            key_value(out, "concepts", total_concepts)
            key_value(out, "concepts_with_english", english)
            key_value(out, "source_snapshot", archive.snapshot)
            for k, v in (counts | archive.counts).items():
                key_value(out, k, v)
            key_value(out, "projection_version", "1")
            key_value(out, "evidence_row_numbering", "zero-based")
            key_value(
                out,
                "coverage",
                {
                    "source": archive.counts,
                    "public": dict(counts),
                    "fields": "Published descriptive assertions, authority identifiers, original relationships and evidence locators. Operational data, private paths and source articles with unclear reuse rights remain in preservation.",
                },
            )
            release_supplement.bind_release(out, archive.snapshot, vocab_hash)
            out.execute("ANALYZE")
            out.commit()
            if out.execute("pragma quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Release integrity check failed")
            print(json.dumps(dict(counts), sort_keys=True), flush=True)
        with open(tmp, "rb") as sealed:
            os.fsync(sealed.fileno())
        os.replace(tmp, outpath)
    finally:
        Path(tmp).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    build(parser.parse_args())
