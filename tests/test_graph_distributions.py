from collections import Counter
import json
import unittest

from graph_distributions import graph_file, file_url
from ops.qualify_ontology_corpus import check_record
from public_identifiers import ORIGIN, public_id

try:
    import rdflib
except ImportError:
    rdflib = None


class GraphDistributionsTests(unittest.TestCase):
    def setUp(self):
        self.profile = {
            "id": "4013925", "type": "Object", "label": "Kinoorgel", "relationships_count": 2,
            "classifications": [{"type": "object_type", "value": "Musikinstrument",
                                 "controlled_term": {"id": "/vocab/work-form/3.1.", "code": "3.1."},
                                 "evidence": ["/api/v1/evidence/class-3511"]}],
            "identifiers": [{"scheme": "MIMUL", "value": "3925", "evidence": ["/api/v1/evidence/inv-3925"]}],
        }
        self.rows = [
            {"type": "catalogue_link", "subject": {"id": "b2817", "url": "/id/b2817"},
             "object": {"id": "4013925", "url": "/id/4013925"}, "source_role": "Rolle",
             "evidence": ["/api/v1/evidence/source-1"]},
            {"type": "catalogue_link", "subject": {"id": "4013925", "url": "/id/4013925"},
             "object": {"id": "literal missing "}, "evidence": ["/api/v1/evidence/source-2"]},
        ]

    def test_numbered_files_preserve_exact_ids_and_refuse_partial_data(self):
        for identifier, path in [(" B2817 ", "%20B2817%20"), ("b2817", "b2817"), ("x/y", "x%2Fy")]:
            self.assertEqual(file_url("cidoc-crm", identifier, 2), f"{ORIGIN}/version/2/data/cidoc-crm/{path}.ttl")
        for invalid in ("0", "01", "١", "2/../1", None):
            with self.assertRaises(ValueError):
                file_url("modon", "4013925", invalid)
        for kind in ("modon", "cidoc-crm"):
            with self.assertRaisesRegex(ValueError, "complete"):
                graph_file(kind, self.profile, self.rows[:1], 1)
            with self.assertRaisesRegex(ValueError, "different edition"):
                graph_file(kind, self.profile, self.rows, 1, editorial_notes=[{"source_edition": 2}])

    def test_full_collections_override_the_compact_profile(self):
        profile = dict(self.profile, classifications_count=2, identifiers_count=2, statements_count=2)
        extra = {"type": "sector", "value": "Branche", "evidence": ["/api/v1/evidence/class-2"]}
        items = [dict(category="classification", **c) for c in [*profile["classifications"], extra]]
        with self.assertRaisesRegex(ValueError, "classifications"):
            graph_file("modon", profile, self.rows, 1)
        with self.assertRaisesRegex(ValueError, "identifiers"):
            graph_file("cidoc-crm", profile, self.rows, 1, statements=items)
        document = graph_file("modon", profile, self.rows, 1, statements=items,
                              identifiers=[*profile["identifiers"], {"scheme": "GND", "value": "123"}])
        classes = [n for n in json.loads(document)["@graph"] if n["@type"] == "mxp:Classification"]
        self.assertEqual(len(classes), 2)

    def test_corpus_qualification_checks_classifications_beyond_an_api_summary(self):
        extra = {"category": "classification", "type": "sector", "value": "Branche",
                 "evidence": ["/api/v1/evidence/class-overflow"]}
        record = {
            "edition": {"fingerprint": "ed-local-qualification"},
            "profile": dict(self.profile, classifications_count=2, statements_count=2),
            "relationships": self.rows,
            "statements": [{"category": "classification", **self.profile["classifications"][0]}, extra],
            "identifiers": self.profile["identifiers"],
        }
        totals = Counter()
        source_rows = set()
        check_record(record, 1, set(), totals, {}, source_rows, set())
        self.assertEqual(totals["classifications"], 2)
        self.assertIn("class-overflow", source_rows)

    def test_modon_all_relationships_and_evidence_in_one_offline_document(self):
        payload = graph_file("modon", self.profile, self.rows, 2)
        self.assertEqual(payload, graph_file("modon", self.profile, reversed(self.rows), 2))
        graph = json.loads(payload)
        self.assertIsInstance(graph["@context"], dict)
        nodes = {node["@id"]: node for node in graph["@graph"]}
        doc = nodes[file_url("modon", self.profile["id"], 2)]
        self.assertEqual(doc["foaf:primaryTopic"], {"@id": public_id(self.profile["id"])})
        self.assertEqual(len(doc["dct:hasPart"]), 3)
        self.assertNotIn("hydra:next", doc)
        self.assertIn(ORIGIN + "/version/2/api/v1/evidence/source-1", nodes)
        unresolved = next(n for n in nodes.values() if n.get("mxp:unresolvedObject"))
        self.assertNotIn("mxp:object", unresolved)
        self.assertEqual(unresolved["mxp:unresolvedObject"], "literal missing ")

    def test_rejects_typing_an_artefact_from_label_or_work_form_alone(self):
        for update in ({"classifications": []}, {"identifiers": []}, {"type": "Resource"},
                       {"identifiers": [{"scheme": "MIMUL", "value": "3925", "evidence": []}]}):
            ttl = graph_file("cidoc-crm", dict(self.profile, **update), self.rows, 1).decode()
            self.assertNotIn("crm:E22_Human-Made_Object", ttl)
        ttl = graph_file("cidoc-crm", self.profile, self.rows, 2).decode()
        self.assertIn("crm:E22_Human-Made_Object", ttl)
        self.assertIn("crm:P70_documents", ttl)
        self.assertIn("/version/2/api/v1/evidence/inv-3925", ttl)
        self.assertIn('mxp:unresolvedObject "literal missing "', ttl)
        self.assertNotIn("owl:sameAs", ttl)
        self.assertNotIn("P14_carried_out_by", ttl)
        self.assertEqual(ttl.encode(), graph_file("cidoc-crm", self.profile, reversed(self.rows), 2))

    @unittest.skipUnless(rdflib, "Independent RDF syntax/semantics check requires RDFLib")
    def test_independent_rdf_parsing_document_entity_and_direction(self):
        from rdflib import Graph, URIRef, Namespace, RDF, Literal
        crm = Namespace("http://www.cidoc-crm.org/cidoc-crm/")
        mxp = Namespace(ORIGIN + "/schema/")
        rel_doc = URIRef(file_url("cidoc-crm", "4013925", 2))
        entity = URIRef(public_id("4013925"))
        ttl = Graph().parse(data=graph_file("cidoc-crm", self.profile, self.rows, 2), format="turtle")
        self.assertIn((rel_doc, crm.P70_documents, entity), ttl)
        self.assertIn((entity, RDF.type, crm["E22_Human-Made_Object"]), ttl)
        self.assertNotIn((rel_doc, RDF.type, crm["E22_Human-Made_Object"]), ttl)
        acts = list(ttl.subjects(crm.P140_assigned_attribute_to, URIRef(public_id("b2817"))))
        self.assertTrue(any((act, crm.P141_assigned, entity) in ttl for act in acts))
        self.assertEqual(len(list(ttl.subjects(mxp.unresolvedObject, Literal("literal missing ")))), 1)
        modon = Graph().parse(data=graph_file("modon", self.profile, self.rows, 2), format="json-ld")
        self.assertEqual(len(list(modon.subjects(RDF.type, mxp.Relationship))), 2)
