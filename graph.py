"""JSON-LD view over original catalogue identities and source-backed assertions."""

from catalogue import ORIGIN, part, public_id

BASE = ORIGIN + "/schema/"
CONTEXT = {
    "@vocab": BASE,
    "schema": "https://schema.org/",
    "prov": "http://www.w3.org/ns/prov#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "name": "schema:name",
    "identifier": "schema:identifier",
    "source": {"@id": "prov:wasDerivedFrom", "@type": "@id"},
    "subject": {"@type": "@id"},
    "object": {"@type": "@id"},
    "concept": {"@type": "@id"},
    "labels": {"@id": "skos:prefLabel", "@container": "@language"},
    "release": {"@type": "@id"},
    "collection": {"@type": "@id"},
}
TYPES = {
    "Resource": "CreativeWork",
    "Sound": "AudioObject",
    "Object": "Thing",
    "Entity": "Thing",
}


def absolute(value):
    return ORIGIN + value if value.startswith("/") else value


def profile_node(d):
    node = {
        "@id": public_id(d["id"]),
        "@type": "schema:" + TYPES.get(d["type"], d["type"]),
        "identifier": d["id"],
        "name": d["label"],
        "recordStatus": d["record_status"],
        "release": ORIGIN + "/api/v1/release?release=" + part(d["dataset_version"]),
        "collection": [
            ORIGIN + d["links"][k]
            for k in ("relationships", "statements", "identifiers", "evidence")
        ],
    }
    if history := d.get("catalogue_history"):
        node["catalogueHistoryStatus"] = history["status"]
        node["http://www.w3.org/2000/01/rdf-schema#seeAlso"] = {"@id": absolute(history["previous"])}
        node["schema:description"] = [{"@value": value, "@language": lang} for lang, value in history["reason"].items()]
        if "replacement" in history:
            node["http://purl.org/dc/terms/isReplacedBy"] = {"@id": absolute(history["replacement"])}
    values = []
    for i in d.get("classifications", []):
        s = {
            "@type": "Classification",
            "classificationType": i["type"],
            "source": [absolute(e) for e in i.get("evidence", [])],
        }
        if c := i.get("controlled_term", {}).get("id"):
            s["concept"] = absolute(c)
        if v := i.get("value") or i.get("source_label") or i.get("label"):
            s["sourceText"] = v
        values.append(s)
    if values:
        node["classification"] = values
    return node


def relationship_node(row):
    sid = row["subject"]["id"]
    oid = row["object"]["id"]
    ev = [absolute(e) for e in row.get("evidence", [])]
    node = {
        "@type": "Relationship",
        "subject": public_id(sid),
        "object": public_id(oid),
        "relationshipType": row["type"],
        "source": ev,
    }
    for key in ("subject", "object"):
        if not row[key].get("url"):
            node.pop(key, None)
            node["unresolved" + key.title()] = row[key]["id"]
    if ev:
        node["@id"] = ev[0] + "#relationship"
    c = row.get("controlled_term") or {}
    if c.get("id"):
        node["concept"] = absolute(c["id"])
    if row.get("role"):
        node["sourceRole"] = row.get("source_role") or row["role"]
    if row.get("term_status"):
        node["termStatus"] = row["term_status"]
    return node
