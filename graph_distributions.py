"""Self-contained, numbered per-record RDF distributions of the public catalogue."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import sys

from ontology_profile import CONTEXT, PROFILE, _edition_iri, record_graph, ref
from public_identifiers import ORIGIN, part, public_id

EXTENSIONS = {"modon": "jsonld", "cidoc-crm": "ttl"}
MEDIA_TYPES = {"modon": "application/ld+json", "cidoc-crm": "text/turtle"}
CRM = "http://www.cidoc-crm.org/cidoc-crm/"
CRM_SPECIFICATION = "https://cidoc-crm.org/html/cidoc_crm_v7.1.3.html"
PREFIXES = {**CONTEXT, "crm": CRM}
CRM_CLASSES = {"Person": "crm:E21_Person", "Organization": "crm:E74_Group",
               "Place": "crm:E53_Place", "Event": "crm:E5_Event"}
WORK_FORM = ORIGIN + "/vocab/work-form/3.1."


def file_url(kind, identifier, edition_number):
    if not re.fullmatch(r"[1-9][0-9]*", str(edition_number)):
        raise ValueError("A positive canonical edition number is required")
    if kind not in EXTENSIONS:
        raise ValueError("Unknown graph distribution")
    return f"{ORIGIN}/version/{edition_number}/data/{kind}/{part(identifier)}.{EXTENSIONS[kind]}"


def _material_instrument_sources(profile, edition):
    """An instrument work-form plus an attested Leipzig object inventory number."""
    if profile["type"] != "Object":
        return []
    forms = [row for row in profile.get("classifications", ()) if row["type"] == "object_type"
             and (row.get("controlled_term") or {}).get("id") == "/vocab/work-form/3.1."
             and row.get("evidence")]
    inventory = [row for row in profile.get("identifiers", ()) if row.get("scheme") == "MIMUL"
                 and row.get("value") and row.get("evidence")]
    if not forms or not inventory:
        return []
    return sorted({_edition_iri(e, edition) for row in [*forms, *inventory] for e in row["evidence"]})


def _crm_nodes(graph, profile, edition, document):
    entity = public_id(profile["id"])
    ident = entity + "#identifier"
    version = f"{ORIGIN}/version/{edition}"
    physical_sources = _material_instrument_sources(profile, edition)
    entity_type = ("crm:E22_Human-Made_Object" if physical_sources
                   else CRM_CLASSES.get(profile["type"], "crm:E1_CRM_Entity"))
    yield {"@id": entity, "@type": entity_type, "rdfs:label": profile["label"],
           "crm:P1_is_identified_by": ref(ident)}
    yield {"@id": ident, "@type": "crm:E42_Identifier", "crm:P190_has_symbolic_content": profile["id"],
           "crm:P2_has_type": ref(PROFILE + "#original-id-scheme")}
    claims = []
    if physical_sources:
        typing = document + "#material-instrument-identification"
        yield {"@id": typing, "@type": "crm:E17_Type_Assignment", "crm:P41_classified": ref(entity),
               "crm:P42_assigned": ref(WORK_FORM), "dct:source": [ref(s) for s in physical_sources]}
    for node in graph["@graph"]:
        cls = node["@type"]
        if cls == "oa:Annotation":
            yield {k: v for k, v in node.items() if k != "omaro:hasEvidence"}
            claims.append(ref(node["@id"]))
        if cls not in ("mxp:Relationship", "mxp:Classification"):
            continue
        # The activity of recording the assertion and its documented result have separate IRIs.
        source_claim = node["@id"]
        assignment = source_claim + "-assignment"
        claims.append(ref(source_claim))
        activity = {"@id": assignment, "@type": "crm:E13_Attribute_Assignment",
                    "dct:references": ref(source_claim), "dct:source": node["prov:wasDerivedFrom"]}
        if "mxp:subject" in node:
            activity["crm:P140_assigned_attribute_to"] = node["mxp:subject"]
        if cls == "mxp:Classification" and "mxp:concept" in node:
            activity.update({"@type": "crm:E17_Type_Assignment", "crm:P41_classified": node["mxp:subject"],
                             "crm:P42_assigned": node["mxp:concept"]})
            yield {"@id": node["mxp:concept"]["@id"], "@type": "crm:E55_Type"}
        if cls == "mxp:Relationship":
            if "mxp:object" in node:
                activity["crm:P141_assigned"] = node["mxp:object"]
            # The source's broad category can describe different properties. Preserve it
            # on the recorded proposition without assigning a specific CRM property.
        yield activity
        yield {k: v for k, v in node.items() if k != "omaro:hasEvidence"}
        for source in node["prov:wasDerivedFrom"]:
            yield {"@id": source["@id"], "@type": "crm:E31_Document", "crm:P70_documents": ref(assignment)}
    yield {"@id": document, "@type": "crm:E31_Document", "crm:P70_documents": ref(entity),
           "dct:isPartOf": ref(version + "/downloads"), "dct:conformsTo": ref(CRM_SPECIFICATION),
           "dct:hasPart": claims, "rdfs:seeAlso": ref(file_url("modon", profile["id"], edition))}


def _iri(value):
    if value.startswith(("https://", "http://")):
        if re.search(r'[\x00-\x20<>"{}|^\x60\\]', value):
            raise ValueError("Invalid character in graph IRI")
        return "<" + value + ">"
    prefix, _, local = value.partition(":")
    if prefix in PREFIXES and re.fullmatch(r"[A-Za-z_][A-Za-z0-9._-]*", local):
        return value
    raise ValueError("Unknown RDF name: " + value)


def _object(value):
    if isinstance(value, dict):
        if "@id" in value:
            return _iri(value["@id"])
        literal = json.dumps(value["@value"], ensure_ascii=False)
        if "@type" in value:
            return literal + "^^" + _iri(value["@type"])
        if "@language" in value:
            if not re.fullmatch(r"[A-Za-z]+(?:-[a-zA-Z0-9]+)*", value["@language"]):
                raise ValueError("Invalid language tag")
            return literal + "@" + value["@language"]
        return literal
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _turtle(nodes):
    # One subject per statement; repeated inputs collapse into RDF graph triples.
    groups = {}
    for node in nodes:
        predicates = groups.setdefault(_iri(node["@id"]), {})
        for key, values in node.items():
            if key == "@id":
                continue
            predicate = "a" if key == "@type" else _iri(key)
            values = values if isinstance(values, list) else [values]
            for value in values:
                obj = _iri(value) if predicate == "a" else _object(value)
                previous = predicates.get(predicate)
                if previous is None:
                    predicates[predicate] = obj
                elif isinstance(previous, set):
                    previous.add(obj)
                elif previous != obj:
                    predicates[predicate] = {previous, obj}
    out = BytesIO()
    for name, iri in PREFIXES.items():
        if out.tell():
            out.write(b"\n\n")
        out.write(f"@prefix {name}: <{iri}> .".encode())
    for subject in sorted(groups):
        predicates = groups.pop(subject)
        parts = [p + " " + (", ".join(sorted(values)) if isinstance(values, set) else values)
                 for p, values in sorted(predicates.items())]
        if parts:
            out.write(("\n\n" + subject + "\n    " + " ;\n    ".join(parts) + " .").encode())
    out.write(b"\n")
    return out.getvalue()


def graph_input_profile(profile, *, statements=None, identifiers=None):
    """Supply the graph with classifications and identifiers from their full collections."""
    profile = dict(profile)
    if statements is not None:
        statements = list(statements)
        if len(statements) != profile.get("statements_count", len(statements)):
            raise ValueError("A graph file requires the complete statement collection")
        profile["classifications"] = [s for s in statements if s.get("category") == "classification"]
    if identifiers is not None:
        profile["identifiers"] = list(identifiers)
    for key in ("classifications", "identifiers"):
        available = len(profile.get(key, ()))
        if profile.get(key + "_count", available) != available:
            raise ValueError("A graph file requires the complete " + key + " collection")
    return profile


def graph_file(kind, profile, relationships, edition_number, *, editorial_notes=(), statements=None, identifiers=None):
    """Return the complete scoped graph, refusing partial relationship pages."""
    document = file_url(kind, profile["id"], edition_number)
    profile = graph_input_profile(profile, statements=statements, identifiers=identifiers)
    rows = list(relationships)
    if "relationships_count" in profile and len(rows) != profile["relationships_count"]:
        raise ValueError("A graph file requires the complete relationship collection")
    notes = list(editorial_notes)
    if any(n.get("source_edition", int(edition_number)) != int(edition_number) for n in notes):
        raise ValueError("Editorial annotation belongs to a different edition")
    graph = record_graph(profile, rows, edition_number, editorial_notes=notes,
                         page_url=file_url("modon", profile["id"], edition_number))
    if kind == "cidoc-crm":
        return _turtle(_crm_nodes(graph, profile, edition_number, document))
    for node in graph["@graph"]:
        if "dct:hasPart" in node:
            node["dct:hasPart"].sort(key=lambda entry: entry["@id"])
    graph["@graph"].sort(key=lambda node: node["@id"])
    # Write one node at a time. Some museum records contain tens of thousands of
    # links. Constructing one Unicode string for the whole document doubles the peak.
    def encode(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()

    out = BytesIO()
    out.write(b'{"@context":' + encode(graph["@context"]) + b',"@graph":[')
    for index, node in enumerate(graph["@graph"]):
        if index:
            out.write(b",")
        out.write(encode(node))
    out.write(b"]}\n")
    return out.getvalue()


def record_inputs(directory, identifier=None, *, index_sha256=None):
    """Read one checked record and its editorial notes at a time from a Portable edition."""
    from static_editions_reader import StaticEdition

    site = json.loads((directory / "site.json").read_bytes())
    notes_data = (directory / "editorial-annotations.json").read_bytes()
    if hashlib.sha256(notes_data).hexdigest() != site["editorialNotesSha256"]:
        raise ValueError("Editorial annotations fail the inventory checksum")
    notes = json.loads(notes_data)
    with StaticEdition(directory, index_sha256 or site["indexSha256"]) as reader:
        edition = reader.index["edition"]
        if site["indexSha256"] != reader.index_sha256:
            raise ValueError("Site metadata selects another edition index")
        if site["edition"] != edition or notes["edition"] != edition["id"]:
            raise ValueError("The index, site and annotations must select the same edition")
        by_record = {}
        for note in notes["notes"]:
            if note.get("source_fingerprint", edition["id"]) != edition["id"]:
                raise ValueError("Editorial annotation refers to a different edition fingerprint")
            for key in {note["subject"], note["object"]}:
                by_record.setdefault(key, []).append(note)
        if identifier is None:
            records = _ordered_records(reader)
        else:
            records = (reader.get(identifier),)
        for record in records:
            profile = record["profile"]
            if record["edition"]["fingerprint"] != edition["id"] or record["edition"]["number"] != edition["number"]:
                raise ValueError("Record belongs to another edition")
            yield record, by_record.get(profile["id"], ())


def _ordered_records(reader):
    for block in reader.index["blocks"]["records"]:
        first = previous = None
        count = 0
        for line in reader.member(block).splitlines():
            record = json.loads(line)
            identifier = record["profile"]["id"]
            if previous is not None and identifier <= previous:
                raise ValueError("Unordered or duplicate record ID in a Portable block")
            if first is None:
                first = identifier
            previous = identifier
            count += 1
            yield record
        if (first, previous, count) != (block["first"], block["last"], block["count"]):
            raise ValueError("Portable block IDs or count differ from the index")


def record_file(kind, record, notes):
    return graph_file(kind, record["profile"], record["relationships"], record["edition"]["number"],
                      editorial_notes=notes, statements=record["statements"], identifiers=record["identifiers"])


def export_records(directory, kind, identifier=None, *, index_sha256=None):
    """Stream (exact ID, serialized bytes) pairs from verified Portable record blocks."""
    for record, notes in record_inputs(directory, identifier, index_sha256=index_sha256):
        yield record["profile"]["id"], record_file(kind, record, notes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export a complete edition-scoped RDF file to stdout.")
    parser.add_argument("edition_directory", type=Path)
    parser.add_argument("kind", choices=EXTENSIONS)
    parser.add_argument("identifier", help="Exact original ID")
    parser.add_argument("--index-sha256", help="Independently obtained digest of the Portable edition index")
    args = parser.parse_args()
    try:
        _, payload = next(export_records(args.edition_directory, args.kind, args.identifier,
                                         index_sha256=args.index_sha256))
        sys.stdout.buffer.write(payload)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, str(exc) + "\n")
