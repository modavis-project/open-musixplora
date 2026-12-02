"""Edition-scoped MODAVIS/OMARO exchange projection over the public catalogue."""

import gzip
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from public_identifiers import ORIGIN, part, public_id

PROFILE = ORIGIN + "/api/v1/ontology-profile/1.0.0"
NETWORK_COMMIT = "cac0a32b1e3ec39dfa898a1174c94d362eea41bb"
OMARO_COMMIT = "8ae8bc74e920f466deefe92bc67598685f96deb5"
CONTEXT = {
    "mxp": ORIGIN + "/schema/",
    "core": "https://w3id.org/modavis/ontology/core#",
    "me": "https://w3id.org/modavis/ontology/evidence#",
    "omaro": "https://w3id.org/modavis/omaro#",
    "dct": "http://purl.org/dc/terms/",
    "prov": "http://www.w3.org/ns/prov#",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "xl": "http://www.w3.org/2008/05/skos-xl#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "oa": "http://www.w3.org/ns/oa#",
    "hydra": "http://www.w3.org/ns/hydra/core#",
    "foaf": "http://xmlns.com/foaf/0.1/",
}


def descriptor():
    return {
        "id": PROFILE,
        "profile_version": "1.0.0",
        "media_type": "application/ld+json",
        "schema_release": [
            {
                "name": "MODAVIS Ontology Network",
                "version": "0.1.0",
                "commit": NETWORK_COMMIT,
                "source": "https://github.com/modavis-project/modavis-ontology-network/releases/tag/0.1.0",
                "shapes": "https://github.com/modavis-project/modavis-ontology-network/tree/"
                + NETWORK_COMMIT
                + "/shapes",
            },
            {
                "name": "OMARO",
                "version": "0.1.0",
                "commit": OMARO_COMMIT,
                "source": "https://github.com/modavis-project/omaro/releases/tag/v0.1.0",
                "shapes": "https://github.com/modavis-project/omaro/blob/"
                + OMARO_COMMIT
                + "/schema/dataset.shacl.ttl",
            },
        ],
        "mappings": [
            {
                "input": "Original ID and catalogued family",
                "terms": [
                    "core:IdentifiedResource",
                    "core:Identifier",
                    "core:identifierValue",
                    "core:identifierScheme",
                    "core:Person",
                    "core:Place",
                    "core:Organization",
                ],
            },
            {
                "input": "Documented relationship with its recorded endpoints, role and source references",
                "terms": [
                    "mxp:Relationship",
                    "prov:wasDerivedFrom",
                    "omaro:hasEvidence",
                    "omaro:Evidence",
                    "me:SourceResource",
                ],
            },
            {
                "input": "Source classification, with attested wording, vocabulary term when identifiable and source references",
                "terms": ["mxp:Classification", "mxp:classificationType", "mxp:sourceText", "mxp:concept", "omaro:hasEvidence"],
            },
            {
                "input": "Attested German preferred wording of a controlled term used by the record",
                "terms": ["skos:Concept", "omaro:LabelAssertion", "xl:Label", "omaro:LabelProfile"],
            },
            {
                "input": "Separately attributed editorial interpretation",
                "terms": ["oa:Annotation", "oa:hasTarget", "dct:creator", "dct:issued", "prov:wasDerivedFrom"],
            },
        ],
        "record_api": "/version/{edition}/api/v1/entities/{original_id}",
        "graph_api": "/version/{edition}/api/v1/entities/{original_id}/ontology",
        "label_policy": {
            "en": "The archive supplies the German wording. An OMARO label assertion requires an identifiable controlled term and a matching German preferred form. Contextual forms of contribution roles remain attached to their occurrences. The native catalogue retains English labels, historical titles, descriptive text and external identifiers.",
            "de": "Der Archivbestand liefert den deutschen Wortlaut. Eine Bezeichnung wird als OMARO-Aussage erfasst, wenn der kontrollierte Begriff identifizierbar ist und sein überlieferter Wortlaut mit der deutschen Vorzugsbezeichnung übereinstimmt. Die kontextabhängigen Formen von Mitwirkungsrollen bleiben an ihre Belegstelle gebunden. Englische Bezeichnungen, historische Titel, Beschreibungstexte und externe Kennungen sind im Katalogdatensatz zugänglich.",
        },
        "namespaces": CONTEXT,
        "scope": {
            "en": "The profile exchanges catalogue identities, source vocabulary labels, relationships and documentary evidence. Labels retain source attribution and unreviewed status. A vocabulary label documents terminology. It does not classify an instrument in Hornbostel–Sachs. The MODAVIS 0.1.0 assertion shape requires an instrument, its builder and a recorded status. General catalogue associations retain the native relationship type.",
            "de": "Das Profil erschließt Katalogidentitäten, überlieferte Vokabularbezeichnungen, Beziehungen und Quellennachweise. Die Bezeichnungen bleiben dem Katalog zugeschrieben und tragen den Prüfstatus „ungeprüft“. Eine Vokabularbezeichnung dokumentiert den Sprachgebrauch. Eine Einordnung eines Instruments nach Hornbostel–Sachs erfordert einen eigenen Nachweis. Das Assertionsschema von MODAVIS 0.1.0 verlangt Angaben zum Instrument, zum Hersteller und zum Status der Aussage. Allgemeine Katalogverknüpfungen behalten ihre ursprüngliche Beziehungsart.",
        },
    }


def ref(iri):
    return {"@id": iri}


def _edition_iri(path, edition):
    """Rebase internal public paths, preserving encoded original IDs and selected edition."""
    parsed = urlsplit(path)
    if parsed.netloc and (parsed.scheme + "://" + parsed.netloc) != ORIGIN:
        raise ValueError("Expected a public musiXplora source reference")
    suffix = parsed.path
    if suffix.startswith("/version/"):
        _, _, _, suffix = suffix.split("/", 3)
        suffix = "/" + suffix
    if not suffix.startswith("/") or suffix.startswith("//"):
        raise ValueError("Invalid catalogue reference")
    # The numbered edition already selects the content of release/supplement queries.
    return ORIGIN + "/version/" + str(edition) + suffix


def _digest(parts):
    value = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


class _Graph:
    def __init__(self, edition):
        self.edition = str(edition)
        self.base = ORIGIN + "/version/" + self.edition
        self.nodes = {}

    def put(self, iri, types, **properties):
        # Multiple collections may cite the same term or evidence in a page.
        node = {"@id": iri, "@type": types, **properties}
        if iri in self.nodes and self.nodes[iri] != node:
            raise ValueError("Conflicting descriptions for one projection resource: " + iri)
        self.nodes[iri] = node
        return ref(iri)

    def label(self, term):
        if not isinstance(term, dict) or not term.get("id", "").startswith("/vocab/"):
            return None
        concept = ORIGIN + term["id"]
        scheme = concept.rsplit("/", 1)[0]
        self.put(scheme, "skos:ConceptScheme")
        metadata = {"skos:inScheme": ref(scheme)}
        if term.get("code"):
            metadata["skos:notation"] = term["code"]
        self.put(concept, "skos:Concept", **metadata)
        # This vocabulary has contextual actor/action forms. An occurrence alone
        # cannot identify which is the preferred lexical form of the concept.
        if term.get("matched_as") or term["id"].startswith("/vocab/contribution-role/"):
            return ref(concept)
        german = term.get("source_label")
        if not german or german != term.get("labels", {}).get("de"):
            return ref(concept)
        # Source wording only. Translated labels and F34 historical titles remain in the native record.
        source = _edition_iri(term["id"], self.edition)
        assertion = source + "#german-source-label"
        label = source + "#german-label"
        profile = source + "#german-label-profile"
        agent = ORIGIN + "/en/about#musixplora"
        registry = "omaro:registry-unicode-scripts-1700"
        literal = {"@value": german, "@language": "de"}
        self.put(agent, "prov:Agent", **{"rdfs:label": "musiXplora, Leipzig"})
        self.put(source, "prov:Entity", **{"foaf:primaryTopic": ref(concept)})
        self.put(registry, "prov:Entity")
        self.put("omaro:review-status-unreviewed", "omaro:ReviewStatus")
        self.put(label, "xl:Label", **{"xl:literalForm": literal, "omaro:labelProfile": ref(profile)})
        self.put(
            assertion,
            "omaro:LabelAssertion",
            **{
                "rdf:subject": ref(concept),
                "rdf:predicate": ref("skos:prefLabel"),
                "rdf:object": literal,
                "omaro:labelResource": ref(label),
                "dct:source": ref(source),
                "omaro:sourceRecord": ref(source),
                "prov:wasAttributedTo": ref(agent),
                "omaro:assertionOrigin": "source-asserted",
                "omaro:reviewStatus": "unreviewed",
                "omaro:reviewStatusResource": ref("omaro:review-status-unreviewed"),
            },
        )
        self.put(
            profile,
            "omaro:LabelProfile",
            **{
                "omaro:labelResource": ref(label),
                "omaro:sourceLabelAssertion": ref(assertion),
                "dct:language": "de",
                "omaro:primaryLanguageSubtag": "de",
                "omaro:scriptRegistry": ref(registry),
                "omaro:translationStatus": "not-applicable",
                "omaro:assertionOrigin": "source-derived",
                "prov:wasDerivedFrom": ref(assertion),
            },
        )
        return ref(concept)

    def evidence(self, sources, assertion):
        occurrences = []
        for source in sources:
            self.put(source, "me:SourceResource", **{"me:sourceUri": {"@value": source, "@type": "xsd:anyURI"}})
            iri = assertion + "-evidence-" + _digest(source)[:24]
            occurrences.append(
                self.put(
                    iri,
                    "omaro:Evidence",
                    **{
                        "dct:bibliographicCitation": "musiXplora · " + self.edition + " · " + source,
                        "omaro:evidenceType": ref("omaro:evidence-type-source-record"),
                        "omaro:evidenceRelation": ref("omaro:evidence-role-documents"),
                        "dct:source": ref(source),
                    },
                )
            )
        return occurrences

    def relationship(self, row):
        # Reify the native source predicate. An unspecified link never becomes a builder/depiction claim.
        sources = sorted({_edition_iri(value, self.edition) for value in row.get("evidence", [])})
        details = {"mxp:relationshipType": row["type"]}
        for endpoint in ("subject", "object"):
            value = row[endpoint]
            if value.get("url"):
                details["mxp:" + endpoint] = ref(public_id(value["id"]))
            else:
                details["mxp:unresolved" + endpoint.title()] = value["id"]
        for field, output in [("controlled_term", "concept"), ("role_term", "roleConcept")]:
            if term := self.label(row.get(field)):
                details["mxp:" + output] = term
                context = row[field]
                if context.get("matched_as"):
                    details["mxp:" + output + "Form"] = context["matched_as"]
                    if context.get("source_label"):
                        details["mxp:" + output + "Wording"] = context["source_label"]
        for field, output in [("term_status", "termStatus"), ("source_direction_code", "sourceDirectionCode")]:
            if field in row:
                details["mxp:" + output] = row[field]
        if role := row.get("source_role") or row.get("role"):
            details["mxp:sourceRole"] = role
        if row.get("role_term") and row.get("direction") in ("incoming", "outgoing"):
            bearer = row["subject" if row["direction"] == "incoming" else "object"]
            if bearer.get("url"):
                details["mxp:roleBearer"] = ref(public_id(bearer["id"]))
            else:
                details["mxp:unresolvedRoleBearer"] = bearer["id"]
        resource = self.base + "/api/v1/ontology-profile#relationship-" + _digest([details, sources])
        details["prov:wasDerivedFrom"] = [ref(source) for source in sources]
        details["omaro:hasEvidence"] = self.evidence(sources, resource)
        return self.put(resource, "mxp:Relationship", **details)

    def classification(self, subject, item):
        details = {"mxp:subject": ref(subject), "mxp:classificationType": item["type"]}
        if term := self.label(item.get("controlled_term")):
            details["mxp:concept"] = term
        wording = item.get("value") or item.get("source_label") or item.get("label")
        if isinstance(wording, (str, int, float)):
            details["mxp:sourceText"] = str(wording)
        sources = sorted({_edition_iri(value, self.edition) for value in item.get("evidence", [])})
        iri = self.base + "/api/v1/ontology-profile#classification-" + _digest([details, sources])
        details["prov:wasDerivedFrom"] = [ref(source) for source in sources]
        details["omaro:hasEvidence"] = self.evidence(sources, iri)
        return self.put(iri, "mxp:Classification", **details)

    def editorial_note(self, note):
        iri = note["id"]
        sources = sorted({_edition_iri(value, self.edition) for value in note["evidence"]})
        agent = note["attributed_to"] + "#openmusixplora"
        self.put(
            agent, "prov:Agent", **{"rdfs:label": "openMusiXplora", "rdfs:seeAlso": ref(note["attributed_to"])}
        )
        return self.put(
            iri,
            "oa:Annotation",
            **{
                "oa:motivatedBy": ref("oa:commenting"),
                "oa:hasTarget": [ref(public_id(note[k])) for k in ("subject", "object")],
                **({"mxp:via": ref(public_id(note["via"]))} if note.get("via") else {}),
                "omaro:hasEvidence": self.evidence(sources, iri + "#note"),
                "oa:bodyValue": [{"@value": v, "@language": k} for k, v in note["labels"].items()],
                "dct:creator": ref(agent),
                "dct:issued": {"@value": note["issued"], "@type": "xsd:date"},
                "prov:wasDerivedFrom": [ref(source) for source in sources],
            },
        )


def record_graph(profile, relationships, edition_number, *, next_url=None, editorial_notes=(), page_url=None):
    """Project one record and the supplied relationship page; never infer links from text."""
    if not str(edition_number).isascii() or not str(edition_number).isdigit() or int(edition_number) < 1:
        raise ValueError("Select a numbered catalogue edition")
    g = _Graph(edition_number)
    ident = profile["id"]
    entity = public_id(ident)
    identifier = entity + "#identifier"
    g.put(
        identifier,
        "core:Identifier",
        **{"core:identifierValue": ident, "core:identifierScheme": ref(PROFILE + "#original-id-scheme")},
    )
    types = ["core:IdentifiedResource"]
    if profile["type"] in ("Person", "Place", "Organization"):
        types.append("core:" + profile["type"])
    g.put(entity, types, **{"core:hasIdentifier": ref(identifier), "rdfs:label": profile["label"]})
    classifications = [g.classification(entity, item) for item in profile.get("classifications", [])]
    relationships = [g.relationship(row) for row in relationships]
    notes = [g.editorial_note(note) for note in editorial_notes]
    page = {
        "foaf:primaryTopic": ref(entity),
        "dct:isPartOf": ref(g.base + "/downloads"),
        "dct:conformsTo": ref(PROFILE),
        "dct:hasPart": classifications + relationships + notes,
    }
    if next_url:
        page["hydra:next"] = ref(next_url if not next_url.startswith("/") else ORIGIN + next_url)
    document = page_url or g.base + "/api/v1/entities/" + part(ident) + "/ontology"
    g.put(document, "prov:Entity", **page)
    return {"@context": CONTEXT, "@graph": list(g.nodes.values())}


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Write one JSON-LD graph per public catalogue record to stdout (JSON Lines)."
    )
    parser.add_argument("records", type=Path, help="Public records JSON Lines or .jsonl.gz")
    parser.add_argument("--edition", type=int, required=True)
    args = parser.parse_args()
    opener = gzip.open if args.records.suffix == ".gz" else open
    with opener(args.records, "rt", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if isinstance(record.get("edition"), dict) and record["edition"].get("number") != args.edition:
                parser.error("Input record belongs to a different edition")
            result = record_graph(record["profile"], record["relationships"], args.edition)
            sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
