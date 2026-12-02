"""Stream the verified edition and check the scoped JSON-LD projection for every original ID."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from graph_distributions import graph_input_profile
from public_identifiers import ORIGIN, public_id
from ontology_profile import _edition_iri, record_graph
from portable_records import PortableRecords
from scholarship import notes_for


def check_record(record, number, targets, totals, label_forms, source_rows, source_places):
    profile = graph_input_profile(
        record["profile"], statements=record["statements"], identifiers=record["identifiers"]
    )
    original = profile["id"]
    notes = notes_for(record["edition"]["fingerprint"], original)
    data = record_graph(profile, record["relationships"], number, editorial_notes=notes)
    nodes = {n["@id"]: n for n in data["@graph"]}
    entity = public_id(original)
    identifier = nodes[nodes[entity]["core:hasIdentifier"]["@id"]]
    if identifier["core:identifierValue"] != original or not identifier["core:identifierScheme"]["@id"]:
        raise ValueError("Original identifier mismatch")
    description = next(n for n in nodes.values() if "dct:hasPart" in n)
    parts = [nodes[part["@id"]] for part in description["dct:hasPart"]]
    projected = [node for node in parts if node["@type"] == "mxp:Relationship"]
    if len(projected) != len(record["relationships"]):
        raise ValueError("Missing source relationship")
    for source, mapped in zip(record["relationships"], projected):
        for side in ("subject", "object"):
            endpoint = source[side]
            if endpoint.get("url"):
                if mapped["mxp:" + side]["@id"] != public_id(endpoint["id"]):
                    raise ValueError("Resolved endpoint mismatch")
                targets.add(endpoint["id"])
            else:
                if mapped["mxp:unresolved" + side.title()] != endpoint["id"] or "mxp:" + side in mapped:
                    raise ValueError("Unresolved endpoint misrepresented")
                totals["unresolved_endpoint_occurrences"] += 1
    classified = [node for node in parts if node["@type"] == "mxp:Classification"]
    if len(classified) != len(profile.get("classifications", [])):
        raise ValueError("Missing source classification")
    for row, mapped in zip(
        [*record["relationships"], *profile.get("classifications", [])], [*projected, *classified]
    ):
        sources = {_edition_iri(value, number) for value in row.get("evidence", [])}
        evidence = [nodes[v["@id"]] for v in mapped["omaro:hasEvidence"]]
        if sources != {n["dct:source"]["@id"] for n in evidence} or sources != {
            n["@id"] for n in mapped["prov:wasDerivedFrom"]
        }:
            raise ValueError("Source references changed")
        for item in evidence:
            if (
                not item["dct:bibliographicCitation"]
                or item["omaro:evidenceType"]["@id"] != "omaro:evidence-type-source-record"
                or item["omaro:evidenceRelation"]["@id"] != "omaro:evidence-role-documents"
                or nodes[item["dct:source"]["@id"]]["@type"] != "me:SourceResource"
            ):
                raise ValueError("Incomplete source documentation")
        totals["evidence_occurrences"] += len(evidence)
    notes_in_graph = [n for n in parts if n["@type"] == "oa:Annotation"]
    if len(notes_in_graph) != len(notes):
        raise ValueError("Missing editorial note")
    for note, occurrence in zip(notes, notes_in_graph):
        if occurrence["dct:creator"]["@id"] != note["attributed_to"] + "#openmusixplora":
            raise ValueError("Editorial attribution changed")
        if {a["@id"] for a in occurrence["prov:wasDerivedFrom"]} != {
            _edition_iri(v, number) for v in note["evidence"]
        }:
            raise ValueError("Editorial evidence changed")
        totals["editorial_annotation_occurrences"] += 1
    source_prefix = ORIGIN + f"/version/{number}/api/v1/"
    for node in nodes.values():
        if node["@type"] == "me:SourceResource":
            route = node["@id"].removeprefix(source_prefix)
            if route.startswith("evidence/"):
                source_rows.add(route[len("evidence/") :])
            elif route.startswith("place-snapshot/places/"):
                source_places.add(route[len("place-snapshot/places/") :])
            else:
                raise ValueError("Unexpected documentary source " + route)
        if node["@type"] == "omaro:LabelAssertion":
            label = nodes[node["omaro:labelResource"]["@id"]]
            lp = nodes[label["omaro:labelProfile"]["@id"]]
            if (
                node["rdf:object"] != label["xl:literalForm"]
                or label["xl:literalForm"]["@language"] != "de"
                or lp["omaro:sourceLabelAssertion"]["@id"] != node["@id"]
                or node["omaro:reviewStatus"] != "unreviewed"
                or not nodes[node["rdf:subject"]["@id"]]["skos:inScheme"]["@id"]
                or nodes[node["omaro:sourceRecord"]["@id"]]["@type"] != "prov:Entity"
            ):
                raise ValueError("Vocabulary label grounding mismatch")
            concept, wording = node["rdf:subject"]["@id"], label["xl:literalForm"]["@value"]
            if label_forms.setdefault(concept, wording) != wording:
                raise ValueError("Conflicting German preferred terms across records for " + concept)
            totals["source_label_assertions_in_record_views"] += 1
    totals.update(records=1, relationships_in_record_views=len(projected), classifications=len(classified))


def qualify(index, pin):
    ids, targets = set(), set()
    counts = Counter()
    label_forms = {}
    source_rows, source_places, place_records = set(), set(), set()
    with PortableRecords(index, index_sha256=pin) as reader:
        number = reader.index["edition"]["number"]
        for block in reader.index["blocks"]["records"]:
            lines = reader.member(block).splitlines()
            if len(lines) != block["count"]:
                raise ValueError("Index count mismatch")
            for line in lines:
                record = json.loads(line)
                original = record["profile"]["id"]
                if original in ids or record["edition"] != {
                    "number": number,
                    "fingerprint": reader.index["edition"]["id"],
                }:
                    raise ValueError("Wrong edition or duplicate identifier")
                ids.add(original)
                try:
                    check_record(record, number, targets, counts, label_forms, source_rows, source_places)
                    if "place" in record.get("place_snapshot", {}):
                        place_records.add(original)
                except (ValueError, KeyError) as error:
                    raise ValueError(f"{original}: {error}") from error
        distinct_source_rows = len(source_rows)
        for block in reader.index["blocks"]["evidence"]:
            for line in reader.member(block).splitlines():
                source_rows.discard(json.loads(line)["evidence_id"])
        if source_rows or source_places - place_records:
            raise ValueError(
                f"Missing documentary sources: {len(source_rows)} rows, {len(source_places - place_records)} places"
            )
        if len(ids) != reader.index["counts"]["records"] or targets - ids:
            raise ValueError("Missing records or unresolved targets with catalogue URLs")
    return {
        "method": "Structural checks on every archive record using the full collections; official SHACL validation uses a separate release test.",
        "edition": number,
        "index_sha256": pin,
        "counts": dict(counts),
        "distinct_resolved_target_ids": len(targets),
        "distinct_checked_german_labels": len(label_forms),
        "distinct_verified_evidence_rows": distinct_source_rows,
        "distinct_verified_source_places": len(source_places),
        "violations": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", type=Path)
    p.add_argument("--index-sha256", required=True)
    args = p.parse_args()
    print(json.dumps(qualify(args.index, args.index_sha256), indent=2))
