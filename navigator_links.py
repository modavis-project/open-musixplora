"""Edition-bound reconciliation supplement for public MODAVIS Navigator links."""

from base64 import urlsafe_b64encode
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
from threading import Lock
import unicodedata
from urllib.parse import quote, urlsplit

EDITION = "ed-3d4263b7e07af35d2133"
RELEASE_SHA256 = "5d29b6614a613e13fed86e36560c13f3efa6faf4b904861751729c1661bf97b6"
RELEASE_REVISION = "nl-" + RELEASE_SHA256[:20]
INDEX = "5d7a352d0e4f387febc55802e4ab87fab92fbda9fe62a7fbe99d3fb9eba5d4cd"
POD = {"version": "1.6.0", "doi": "10.5281/zenodo.22308263",
       "core_sha256": "fba89816c5a02c268b559d2b356c712b01e0fd890a11973b8f8e39989506c67e"}
RELATIONS = {
    "identity": "The original record and the identified POD entry describe the same person or place.",
    "geographic-context": "The Navigator page groups organ and site evidence for the corresponding geographic area.",
    "enclosing-area": "Navigator documents the administrative area containing the place, as recorded in Edition 1."
}
GEONAMES = {
    "title": "GeoNames geographical database",
    "url": "https://www.geonames.org/",
    "license": "https://creativecommons.org/licenses/by/4.0/",
    "retrieved": "2026-12-01",
    "files": [
        {"url": "https://download.geonames.org/export/dump/cities500.zip",
         "sha256": "8be9c75e183ad1b3f2c1e3664059584a6de642da1a0541704bf00f619910d4af"},
        {"url": "https://download.geonames.org/export/dump/admin1CodesASCII.txt",
         "sha256": "2e4867f5397acb056ea26377601b57af37cb4c81399770225018e9e439e91ad3"},
        {"url": "https://download.geonames.org/export/dump/admin2Codes.txt",
         "sha256": "e8b40e08b32e441e3ca22e6607b19f37b85c293d02757a4e6aab0cad5d607794"},
    ],
}
SCHEMA = "openmxp.navigator-links/v1"
REGISTER_SOURCES = json.loads((Path(__file__).parent / "web" / "navigator-geographic-sources.json").read_bytes())
API = "/api/v1/navigator-links"
DIRECTORY = Path(__file__).with_name("public-data") / "navigator-links"
MDVS = re.compile(r"MDVS:(ENTY|LOCN):([0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z])")
AREA = re.compile(r"locadmin:([0-9a-f]{48})")
MUNICIPALITY = re.compile(r"locadmin:statistikportal:[0-9]{8}:municipality")
PUBLIC_FIELDS = {"source_id", "source_type", "target_id", "target_label", "relation", "method", "evidence"}


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def text(value, maximum, *, original_id=False):
    return isinstance(value, str) and 0 < len(value) <= maximum and (original_id or value.strip() == value) and all(
        ord(char) >= 32 and ord(char) != 127 for char in value
    )


def addresses(target, label):
    if match := MDVS.fullmatch(target):
        category, suffix = match.groups()
        page, pid = ("entities", "entity") if category == "ENTY" else ("places", "location")
        return {"navigator_url": f"https://navigator.modavis.org/{page}/{suffix}",
                "w3id": f"https://w3id.org/modavis/{pid}/{suffix}"}
    if match := AREA.fullmatch(target):
        # Same route as Navigator's public_areas._area_url. The token carries the full identifier.
        slug = re.sub(r"[\W_]+", "-", unicodedata.normalize("NFKC", label).casefold()).strip("-")[:64].rstrip("-") or "area"
        token = urlsafe_b64encode(bytes.fromhex(match[1])).decode("ascii")
        return {"navigator_url": "https://navigator.modavis.org/areas/" + quote(slug + "~" + token, safe="-~")}
    if MUNICIPALITY.fullmatch(target):
        return {"navigator_url": "https://navigator.modavis.org/areas/" + quote(target, safe="")}
    raise ValueError(f"Unknown Navigator target: {target}")


EXTERNAL_AUTHORITY = re.compile(
    r"https://(?:www\.wikidata\.org/entity/Q[1-9][0-9]*|d-nb\.info/gnd/[0-9][0-9X-]{3,15}|viaf\.org/viaf/[0-9]+)"
)


def public_reference(value):
    if not text(value, 1024) or any(c.isspace() or c == chr(92) for c in value):
        return False
    try:
        url = urlsplit(value)
        return bool(url.scheme == "https" and url.hostname and not url.username and not url.password)
    except ValueError:
        return False


def check_external_qualifications(notes):
    if not isinstance(notes, list) or not 1 <= len(notes) <= 16:
        raise ValueError("Invalid external authority notes")
    seen = set()
    for note in notes:
        if not isinstance(note, dict) or set(note) != {"code", "authority", "scope", "references", "note"}:
            raise ValueError("Incomplete external authority note")
        scope = note["scope"]
        expected = "authority-reference-chronology" if scope == "chronology" else "authority-reference-scope"
        refs = note["references"]
        if (scope not in ("chronology", "family", "organization", "ensemble", "different-person")
                or note["code"] != expected or not isinstance(note["authority"], str)
                or not EXTERNAL_AUTHORITY.fullmatch(note["authority"]) or note["authority"] in seen
                or not isinstance(refs, list) or not 1 <= len(refs) <= 8 or not all(public_reference(r) for r in refs)
                or len(set(refs)) != len(refs) or not isinstance(note["note"], dict)
                or set(note["note"]) != {"de", "en"} or not all(text(v, 600) for v in note["note"].values())):
            raise ValueError("Invalid or duplicate external authority note")
        seen.add(note["authority"])


def check_additional_area_views(row):
    views = row["additional_area_views"]
    if (row["source_type"] != "Place" or row["relation"] != "geographic-context" or
            row["method"] != "place-us-census-verified-area-views" or not AREA.fullmatch(row["target_id"]) or
            not isinstance(views, list) or not 1 <= len(views) <= 4):
        raise ValueError("Additional area views require a documented US city assignment")
    seen = {row["target_id"]}
    for view in views:
        if not isinstance(view, dict) or set(view) != {"target_id", "target_label", "navigator_url"}:
            raise ValueError("Invalid additional area view fields")
        target = view["target_id"]
        if (not isinstance(target, str) or not AREA.fullmatch(target) or target in seen or
                view["target_label"] != row["target_label"] or
                view["navigator_url"] != addresses(target, row["target_label"])["navigator_url"]):
            raise ValueError("Duplicate or incompatible city area view")
        seen.add(target)


PERSON_PROFILE_METHODS = {"pod-original-identifier", "documented-work-and-biography", "documented-instrument-and-actor"}
LEDGER_METHOD = "pod-source-person-ledger"


def check_person_profile(row):
    profile = row["person_profile"]
    fields = {"target_id", "target_label", "navigator_url", "w3id", "method", "evidence"}
    if row["source_type"] != "Person" or row["relation"] != "identity" or not isinstance(profile, dict) or set(profile) != fields:
        raise ValueError("Invalid public person profile fields")
    match = MDVS.fullmatch(profile["target_id"]) if isinstance(profile["target_id"], str) else None
    if not match or match[1] != "ENTY" or not text(profile["target_label"], 512):
        raise ValueError("Invalid public person profile target")
    token = match[2]
    evidence = profile["evidence"]
    if (profile["navigator_url"] != "https://navigator.modavis.org/people/" + token
            or profile["w3id"] != "https://w3id.org/modavis/entity/" + token
            or profile["method"] not in PERSON_PROFILE_METHODS
            or not isinstance(evidence, list) or not 1 <= len(evidence) <= 64
            or not all(text(item, 512) for item in evidence)):
        raise ValueError("Unverified person profile URL, identifier or evidence")
    if profile["target_id"] != row["target_id"] and (
            row["method"] != LEDGER_METHOD or profile["method"] == "pod-original-identifier"):
        raise ValueError("A separately numbered actor profile requires documentary evidence")


def accepted(row):
    supplied = row.get("navigator_url")
    if supplied is not None:
        row = {k: v for k, v in row.items() if k != "navigator_url"}
    if set(row) - {"qualification", "authority_qualifications", "additional_area_views", "person_profile"} != PUBLIC_FIELDS:
        raise ValueError("Invalid public reconciliation fields")
    if not text(row["source_id"], 250, original_id=True) or not text(row["target_label"], 512) or not text(row["target_id"], 120):
        raise ValueError("Invalid source identifier or Navigator target")
    source_type, target, relation = row["source_type"], row["target_id"], row["relation"]
    if not ((source_type == "Person" and target.startswith("MDVS:ENTY:") and relation == "identity")
            or (source_type == "Place" and target.startswith("MDVS:LOCN:") and relation in ("identity", "geographic-context"))
            or (source_type == "Place" and target.startswith("locadmin:") and relation in ("geographic-context", "enclosing-area"))):
        raise ValueError("Incompatible record type, Navigator target and relation")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,95}", row["method"]):
        raise ValueError("Invalid reconciliation method")
    evidence = row["evidence"]
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= 64 or not all(text(item, 512) for item in evidence):
        raise ValueError("Missing or invalid public evidence")
    if "qualification" in row:
        q = row["qualification"]
        keys = {"code","event","catalogue_year","authority_year","authority","assessment","note"}
        assessment = "https://navigator.modavis.org/api/workbench/occurrences?actor=" + target.split(":")[-1] + "&status=authority_conflict"
        if (row["method"] != "pod-original-identifier" or source_type != "Person" or
                not isinstance(q, dict) or set(q) != keys or q["code"] != "authority-date-discrepancy" or
                q["event"] not in ("birth", "death") or
                not all(type(q[k]) is int and 1 <= q[k] <= 9999 for k in ("catalogue_year","authority_year")) or
                q["catalogue_year"] == q["authority_year"] or q["assessment"] != assessment or
                not isinstance(q["authority"], str) or not re.fullmatch(r"https://d-nb\.info/gnd/[0-9][0-9X-]{3,15}", q["authority"]) or
                not isinstance(q["note"], dict) or set(q["note"]) != {"de","en"} or
                not all(text(v, 600) for v in q["note"].values())):
            raise ValueError("Invalid chronology qualification on a POD identifier")
    if "authority_qualifications" in row:
        if source_type != "Person" or row["method"] != "pod-original-identifier":
            raise ValueError("External authority notes require an inherited person identifier")
        check_external_qualifications(row["authority_qualifications"])
    if row["method"] == LEDGER_METHOD and source_type != "Person":
        raise ValueError("Original person ledger assignments require a person")
    if "person_profile" in row:
        check_person_profile(row)
        row = {**row, "person_profile": {**row["person_profile"], "evidence": sorted(set(row["person_profile"]["evidence"]))}}
    if "additional_area_views" in row:
        check_additional_area_views(row)
    urls = addresses(target, row["target_label"])
    if supplied is not None and supplied != urls["navigator_url"]:
        raise ValueError("Navigator route differs from the canonical target URL")
    return {**row, "evidence": sorted(set(evidence)), **urls}


def document(rows):
    records = {}
    counts = Counter()
    methods = Counter()
    seen = set()
    for raw in rows:
        row = accepted(raw)
        key = row.pop("source_id")
        pair = (key, row["target_id"])
        previous = records.setdefault(key, [])
        if pair in seen or any(item["source_type"] != row["source_type"] for item in previous):
            raise ValueError("Duplicate or incompatible assignment for " + key)
        if row["relation"] == "identity" and any(item["relation"] == "identity" for item in previous):
            raise ValueError("Conflicting identity assignment for " + key)
        seen.add(pair)
        previous.append(row)
        counts[row["source_type"] + "/" + row["relation"]] += 1
        methods[row["method"]] += 1
    if not records:
        raise ValueError("An empty supplement cannot be activated")
    for group in records.values():
        group.sort(key=lambda item: (item["relation"], item["target_id"]))
    registers = {method: source for method, source in REGISTER_SOURCES.items() if method in methods}
    return {"schema": SCHEMA, "edition": {"number": 1, "id": EDITION, "portable_index_sha256": INDEX},
            "pod": POD, "relation_definitions": RELATIONS, "counts": dict(counts), "methods": dict(methods),
            **({"additional_source": GEONAMES} if any(method.startswith("geonames-") for method in methods) else {}),
            **({"register_sources": registers} if registers else {}), "linked_records": len(records), "records": records}


def grouped(records):
    buckets = {}
    for key, items in records.items():
        buckets.setdefault(sha(key.encode())[:2], {})[key] = items
    return buckets


def compressed(group):
    output = BytesIO()
    with gzip.GzipFile(fileobj=output, mode="wb", filename="", mtime=0, compresslevel=6) as stream:
        stream.write(encoded(group))
    return output.getvalue()


def manifest(doc, digest, size, shards):
    return {**{k: v for k, v in doc.items() if k != "records"}, "sha256": digest, "bytes": size,
            "file": "navigator-links-" + digest + ".json", "version": "nl-" + digest[:20],
            "shard_format": "json.gz", "shards": shards}


def save(doc, new_directory):
    raw = encoded(doc)
    digest = sha(raw)
    new_directory.mkdir(parents=True, exist_ok=False)
    shards = {}
    for bucket, group in grouped(doc["records"]).items():
        payload = compressed(group)
        (new_directory / (bucket + ".json.gz")).write_bytes(payload)
        shards[bucket] = sha(payload)
    info = manifest(doc, digest, len(raw), shards)
    (new_directory / info["file"]).write_bytes(raw)
    (new_directory / "manifest.json").write_bytes(encoded(info))
    # Keep the application image readable by its unprivileged archive user.
    new_directory.chmod(0o755)
    for path in new_directory.iterdir():
        path.chmod(0o644)
    return info


def metadata(path, edition):
    if edition != EDITION or not (path / "manifest.json").exists():
        return None
    if (path / "manifest.json").stat().st_size > 128 << 10:
        raise ValueError("Oversized Navigator manifest")
    info = json.loads((path / "manifest.json").read_bytes())
    digest = info["sha256"]
    if (info["schema"] != SCHEMA or info["edition"] != {"id": EDITION, "number": 1, "portable_index_sha256": INDEX}
            or info["pod"] != POD or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or info["file"] != "navigator-links-" + digest + ".json" or info["version"] != "nl-" + digest[:20]
            or info["shard_format"] != "json.gz" or not 1 <= len(info["shards"]) <= 256
            or not all(re.fullmatch(r"[a-f0-9]{2}", b) and re.fullmatch(r"[a-f0-9]{64}", h)
                       for b, h in info["shards"].items())
            or (path / info["file"]).stat().st_size != info["bytes"]):
        raise ValueError("Invalid edition, file or shard inventory in the Navigator manifest")
    return info


def verified_shard(path, bucket, expected):
    target = path / (bucket + ".json.gz")
    if target.stat().st_size > 1 << 20:
        raise ValueError("Oversized Navigator shard")
    raw = target.read_bytes()
    if sha(raw) != expected:
        raise ValueError("Navigator shard checksum mismatch")
    with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
        decoded = stream.read((2 << 20) + 1)
    if len(decoded) > 2 << 20:
        raise ValueError("Oversized uncompressed Navigator shard")
    return json.loads(decoded)


def read(path, edition):
    """Complete independent qualification. The request path uses bounded shards instead."""
    info = metadata(path, edition)
    if not info:
        return None
    raw = (path / info["file"]).read_bytes()
    if sha(raw) != info["sha256"]:
        raise ValueError("Navigator supplement checksum mismatch")
    doc = json.loads(raw)
    inputs = ({"source_id": key, **{k: v for k, v in row.items() if k not in ("navigator_url", "w3id")}}
              for key, items in doc["records"].items() for row in items)
    if document(inputs) != doc:
        raise ValueError("Invalid accepted public Navigator assignments")
    buckets = grouped(doc["records"])
    if manifest(doc, info["sha256"], len(raw), info["shards"]) != info or set(buckets) != set(info["shards"]):
        raise ValueError("Navigator supplement bindings differ")
    for bucket, group in buckets.items():
        if verified_shard(path, bucket, info["shards"][bucket]) != group:
            raise ValueError("Navigator shard disagrees with the accepted public assignments")
    return info, doc["records"]


def folder(edition):
    return Path(os.getenv("OPENMXP_NAVIGATOR_LINKS") or DIRECTORY) / edition


_lookup_lock = Lock()
_cached_metadata = lru_cache(maxsize=3)(metadata)
_cached_shard = lru_cache(maxsize=12)(verified_shard)


def installed(edition):
    with _lookup_lock:
        return _cached_metadata(folder(edition), edition)


def attach(profile, edition):
    if profile["type"] not in ("Person", "Place"):
        return
    info = installed(edition)
    if not info:
        return
    key = profile["id"]
    bucket = sha(key.encode())[:2]
    expected = info["shards"].get(bucket)
    if not expected:
        return
    with _lookup_lock:
        items = _cached_shard(folder(edition), bucket, expected).get(key)
    if items:
        if any(item["source_type"] != profile["type"] for item in items):
            raise ValueError("Navigator link source type differs from the catalogue")
        profile["navigator_links"] = {"version": info["version"], "items": items}
        profile["links"]["navigator_crosswalk"] = API + "/" + info["file"]


def legacy_links(profile, references):
    result = []
    for ref in references:
        if ref.get("scheme") != "modavis-actor":
            continue
        target = ref.get("value", "")
        if not MDVS.fullmatch(target) or not target.startswith("MDVS:ENTY:"):
            continue
        urls = addresses(target, "")
        if urls["w3id"] == ref.get("uri"):
            result.append({"target_id": target, "target_label": profile["label"], "relation": "identity", **urls})
    return result


def target_ids(items):
    return {entry["target_id"] for row in items for entry in (row, row.get("person_profile")) if entry}


def display_items(profile, references):
    items = list(profile.get("navigator_links", {}).get("items", []))
    present = target_ids(items)
    return items + [row for row in legacy_links(profile, references) if row["target_id"] not in present]


def add_jsonld(node, profile):
    see_also = "http://www.w3.org/2000/01/rdf-schema#seeAlso"

    def append(property_id, url):
        existing = node.get(property_id, [])
        values = list(existing) if isinstance(existing, list) else [existing]
        value = {"@id": url}
        if value not in values:
            values.append(value)
        node[property_id] = values

    for item in profile.get("navigator_links", {}).get("items", []):
        property_id = "schema:sameAs" if item["relation"] == "identity" else see_also
        append(property_id, item.get("w3id") or item["navigator_url"])
        if actor := item.get("person_profile"):
            append(see_also, actor["navigator_url"])
        for view in item.get("additional_area_views", []):
            append(see_also, view["navigator_url"])


def export_portable(dest, edition, pinned):
    source = folder(edition)
    binding = read(source, edition)
    return export_binding(dest, edition, pinned, binding, source=source)


def export_binding(dest, edition, pinned, binding, *, source):
    if not binding:
        return None
    if edition != EDITION or pinned != INDEX:
        raise ValueError("Navigator links require the verified Edition 1 Portable index")
    info = binding[0]
    relative = "navigator-links/" + info["version"]
    target = dest / relative
    target.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(source / info["file"], target / info["file"])
    with (target / info["file"]).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != info["sha256"]:
            raise ValueError("Copied Navigator crosswalk differs")
    # Preserve the reviewed bytes across compressors and platforms. Some static hosts
    # serve a .gz file with Content-Encoding: gzip, so browsers receive its decoded bytes.
    decoded = {}
    for bucket, digest in info["shards"].items():
        name = bucket + ".json.gz"
        raw = (source / name).read_bytes()
        if sha(raw) != digest:
            raise ValueError("Copied Navigator shard differs")
        (target / name).write_bytes(raw)
        decoded[bucket] = sha(gzip.decompress(raw))
    (target / "manifest.json").write_bytes(encoded(info))
    return {**{k:info[k] for k in ("version", "sha256", "file", "shards", "shard_format")},
            **({"register_sources":info["register_sources"]} if "register_sources" in info else {}),
            "edition": edition, "directory": relative + "/", "decoded_shards": decoded}


def verify_portable(dest, binding, edition, pinned):
    if (edition != EDITION or pinned != INDEX or binding.get("edition") != edition
            or not re.fullmatch(r"nl-[0-9a-f]{20}", binding.get("version", ""))
            or binding.get("directory") != "navigator-links/" + binding["version"] + "/"):
        raise ValueError("Invalid Portable Navigator link binding")
    info, rows = read(dest / binding["directory"], edition)
    if any(info[k] != binding[k] for k in ("version", "file", "sha256", "shards", "shard_format")):
        raise ValueError("Navigator metadata differs between the site and supplement")
    if binding.get("register_sources") != info.get("register_sources"):
        raise ValueError("Portable register attribution differs from the reconciliation manifest")
    decoded = {bucket: sha(gzip.decompress((dest / binding["directory"] / (bucket + ".json.gz")).read_bytes()))
               for bucket in info["shards"]}
    if decoded != binding.get("decoded_shards"):
        raise ValueError("Incorrect decoded Navigator shard checksums")
    return len(rows)
