"""Edition-specific SKOS description of a concept in the public vocabulary registry."""

from hashlib import sha256
import json

from ontology_profile import CONTEXT, _Graph, ref


def concept_graph_path(term_id):
    """Use the exact concept IRI path while avoiding host filename rules."""
    return "vocabulary-graphs/" + sha256(term_id.encode("utf-8")).hexdigest() + ".jsonld"


def portable_vocabulary(reader):
    """Read the edition's vocabulary from its verified Portable index."""
    metadata = reader.index["metadata"]
    block = metadata.get("edition-vocabulary.json") or metadata["vocabulary.json"]
    return json.loads(reader.member(block))


def _labels(labels):
    return [{"@value": value, "@language": lang} for lang, value in labels.items() if value]


def concept_graph(term, edition_selector):
    """Project a read-only registry entry; the edition identifies the source of its labels."""
    graph = _Graph(edition_selector)
    # The registry's German headword transcribes the source vocabulary. An explicit
    # occurrence, if supplied, keeps its own spelling and the profile's match rules.
    concept = graph.label({"source_label": term["labels"].get("de"), **term})
    node = graph.nodes[concept["@id"]]
    node["skos:prefLabel"] = _labels(term["labels"])
    source = graph.base + term["id"]
    if source + "#german-label" in graph.nodes:
        node["xl:prefLabel"] = ref(source + "#german-label")

    forms = term.get("forms", [])
    contextual = {(language, value) for form in forms for language, value in form["labels"].items()}
    variants = [
        {"@value": value, "@language": lang}
        for lang, values in term.get("aliases", {}).items() for value in dict.fromkeys(values)
        if value and value != term["labels"].get(lang) and (lang, value) not in contextual
    ]
    if variants:
        node["skos:altLabel"] = variants
    if forms:
        node["mxp:contextualForm"] = [
            {"mxp:formType": form["type"], "rdfs:label": _labels(form["labels"])} for form in forms
        ]
    if term.get("identifiers"):
        node["mxp:sourceIdentifier"] = [
            {"mxp:scheme": item["scheme"], "rdf:value": item["value"],
             **({"mxp:labelForm": item["label_form"]} if "label_form" in item else {})}
            for item in term["identifiers"]
        ]
    if term.get("mappings"):
        # These crosswalks name a local target key in a dated registry, without a target IRI.
        node["mxp:registryMapping"] = [
            {"mxp:scheme": item["scheme"], "mxp:schemeVersion": item["version"],
             "mxp:conceptKey": item["concept"], "mxp:relation": item["relation"]}
            for item in term["mappings"]
        ]
    for field, predicate in (("source_direction", "mxp:sourceDirectionCode"),
                             ("relationship_type", "mxp:relationshipTypeCode"),
                             ("translation_status", "mxp:translationStatus")):
        if field in term:
            node[predicate] = term[field]

    api = graph.base + "/api/v1" + term["id"]
    graph.put(api + "?format=jsonld", "prov:Entity", **{
        "foaf:primaryTopic": concept, "dct:source": ref(api + "?format=json"),
    })
    return {"@context": CONTEXT, "@graph": list(graph.nodes.values())}
