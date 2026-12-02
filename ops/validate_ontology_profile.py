"""Test JSON-LD against both release SHACL graphs, reading exact revisions from local Git objects."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ontology_profile import CONTEXT, NETWORK_COMMIT, OMARO_COMMIT


def paths(repo, rev, folder):
    output = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", "--name-only", rev, folder])
    return [p for p in output.decode().splitlines() if p.endswith(".ttl")]


def release_graph(repo, rev, filenames):
    from rdflib import Graph

    g = Graph()
    for name in sorted(filenames):
        data = subprocess.check_output(["git", "-C", str(repo), "show", f"{rev}:{name}"])
        g.parse(data=data, format="turtle", publicID="https://example.invalid/release/" + name)
    return g


def check(data, modavis_repo, omaro_repo):
    from rdflib import Graph, Namespace, RDF, SH
    from pyshacl import validate

    core = Namespace(CONTEXT["core"])
    omaro = Namespace(CONTEXT["omaro"])
    checks = {}
    modavis_shapes = paths(modavis_repo, NETWORK_COMMIT, "shapes")
    ontologies = paths(modavis_repo, NETWORK_COMMIT, "ontology") + paths(
        modavis_repo, NETWORK_COMMIT, "vocab"
    )
    releases = (
        (
            "MODAVIS",
            release_graph(modavis_repo, NETWORK_COMMIT, modavis_shapes),
            release_graph(modavis_repo, NETWORK_COMMIT, ontologies),
            [(core.Identifier, core.identifierValue)],
        ),
        (
            "OMARO",
            release_graph(omaro_repo, OMARO_COMMIT, ["schema/dataset.shacl.ttl"]),
            None,
            [(omaro.Evidence, omaro.evidenceRelation), (omaro.LabelAssertion, omaro.sourceRecord)],
        ),
    )
    for name, shapes, definitions, required in releases:

        def evaluate(graph):
            ok, report, _ = validate(
                graph, shacl_graph=shapes, ont_graph=definitions, advanced=True, inference=None
            )
            return bool(ok), len(set(report.subjects(RDF.type, SH.ValidationResult)))

        ok, errors = evaluate(data)
        controls = []
        for cls, predicate in required:
            focus = next(data.subjects(RDF.type, cls), None)
            if focus is None:
                raise ValueError(f"The verification sample has no {cls} instances")
            damaged = Graph()
            damaged += data
            damaged.remove((focus, predicate, None))
            accepted, violations = evaluate(damaged)
            controls.append(
                {
                    "class": str(cls),
                    "removed": str(predicate),
                    "violations": violations,
                    "rejected": not accepted,
                }
            )
        checks[name] = {"conforms": ok, "violations": errors, "negative_controls": controls}
    return checks


# Eleven independent records, including two original IDs that differ only in case.
EDITION_ONE_SAMPLE = (
    "1002679",
    "3000335",
    "3000401",
    "3030053",
    "4039020",
    "5419020",
    "5429020",
    "B2817",
    "a0002",
    "b2817",
    "f0394",
)


def documents(paths, sample_base):
    for path in paths:
        yield str(path), path.read_bytes()
    if sample_base:
        for identifier in EDITION_ONE_SAMPLE:
            route = f"/version/1/api/v1/entities/{identifier}/ontology?limit=12"
            with urlopen(sample_base.rstrip("/") + route, timeout=30) as response:
                if response.headers.get_content_type() != "application/ld+json":
                    raise ValueError("Expected a JSON-LD representation for " + route)
                yield route, response.read()


def main():
    from rdflib import Graph, RDF
    import pyshacl, rdflib

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--modavis", type=Path, required=True, help="Clone of modavis-project/modavis-ontology-network"
    )
    p.add_argument("--omaro", type=Path, required=True, help="Clone of modavis-project/omaro")
    p.add_argument(
        "documents",
        type=Path,
        nargs="*",
        help="Projected JSON-LD files. Include source evidence and an eligible vocabulary label.",
    )
    p.add_argument(
        "--edition-one-sample",
        metavar="ORIGIN",
        help="Fetch the eleven documented edition 1 examples from a running service.",
    )
    args = p.parse_args()
    if not args.documents and not args.edition_one_sample:
        p.error("Supply JSON-LD documents or an edition one sample origin")
    combined = Graph()
    files = []
    for name, raw in documents(args.documents, args.edition_one_sample):
        document = json.loads(raw)
        if document.get("@context") != CONTEXT:
            p.error("Expected the embedded openMusiXplora profile context")
        combined.parse(data=raw, format="json-ld")
        files.append({"document": name, "sha256": hashlib.sha256(raw).hexdigest()})
    checks = check(combined, args.modavis, args.omaro)
    result = {
        "network_commit": NETWORK_COMMIT,
        "omaro_commit": OMARO_COMMIT,
        "rdflib": rdflib.__version__,
        "pyshacl": pyshacl.__version__,
        "documents": files,
        "triples": len(combined),
        "types": dict(sorted(Counter(map(str, combined.objects(None, RDF.type))).items())),
        "checks": checks,
    }
    print(json.dumps(result, indent=2))
    return (
        0
        if all(
            item["conforms"] and all(control["rejected"] for control in item["negative_controls"])
            for item in checks.values()
        )
        else 1
    )


if __name__ == "__main__":
    sys.exit(main())
