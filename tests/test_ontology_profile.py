import unittest

from catalogue import ORIGIN
from ontology_profile import descriptor, record_graph


class OntologyProfileTests(unittest.TestCase):
    def setUp(self):
        self.term = {
            "id": "/vocab/work-form/6.4.",
            "code": "6.4.",
            "source_label": "Toninformationsträger",
            "labels": {"de": "Toninformationsträger", "en": "sound information carrier"},
        }
        self.record = {
            "id": "4039020",
            "label": "Notenrolle",
            "type": "Object",
            "classifications": [
                {
                    "type": "object_type",
                    "controlled_term": self.term,
                    "value": "Toninformationsträger",
                    "evidence": ["/api/v1/evidence/class-9424"],
                }
            ],
        }
        self.edge = {
            "subject": {"id": "5419020", "url": "/id/5419020"},
            "object": {"id": "4039020", "url": "/id/4039020"},
            "type": "catalogue_link",
            "term_status": "unspecified",
            "direction": "incoming",
            "evidence": ["/api/v1/evidence/d80b9317f24bf9aa08f50d60-138216"],
        }

    def test_source_label_is_an_attributed_assertion_and_classification_stays_native(self):
        graph = record_graph(self.record, [self.edge], 1)
        nodes = {n["@id"]: n for n in graph["@graph"]}
        claim = next(n for n in nodes.values() if n["@type"] == "omaro:LabelAssertion")
        self.assertEqual(claim["rdf:object"], {"@value": "Toninformationsträger", "@language": "de"})
        self.assertEqual(claim["omaro:reviewStatus"], "unreviewed")
        self.assertIn(claim["omaro:sourceRecord"]["@id"], nodes)
        classifications = [n for n in nodes.values() if n["@type"] == "mxp:Classification"]
        self.assertEqual(classifications[0]["mxp:concept"], claim["rdf:subject"])
        self.assertFalse(
            any(
                "omaro:ClassificationAssertion" in n["@type"] or "core:MusicalInstrument" in n["@type"]
                for n in nodes.values()
            )
        )
        self.term["source_label"] = "something else"
        self.assertFalse(
            any(n["@type"] == "omaro:LabelAssertion" for n in record_graph(self.record, [], 1)["@graph"])
        )

    def test_uncoded_concept_and_contextual_contribution_role(self):
        self.term.pop("code")
        self.term["id"] = "/vocab/music-occupation/uncoded-01"
        term = dict(self.term, id="/vocab/contribution-role/04.", code="04.")
        items = []
        for form, wording in (("actor", "Hersteller"), ("action", "Herstellung")):
            variant = dict(term, matched_as=form, source_label=wording, labels={"de": wording})
            items.append(dict(self.edge, controlled_term=variant))
        graph = record_graph(self.record, items, 1)
        concepts = [n for n in graph["@graph"] if n["@type"] == "skos:Concept"]
        uncoded = next(n for n in concepts if n["@id"].endswith("uncoded-01"))
        self.assertNotIn("skos:notation", uncoded)
        claims = [n for n in graph["@graph"] if n["@type"] == "omaro:LabelAssertion"]
        self.assertEqual([n["rdf:subject"]["@id"] for n in claims], [uncoded["@id"]])
        links = [n for n in graph["@graph"] if n["@type"] == "mxp:Relationship"]
        self.assertEqual([n["mxp:conceptWording"] for n in links], ["Hersteller", "Herstellung"])

    def test_editorial_note_has_separate_targets_creator_and_date(self):
        note = {
            "id": ORIGIN + "/version/1/info#scan-context",
            "subject": "5429020",
            "object": "4039020",
            "attributed_to": ORIGIN + "/en/about",
            "issued": "2026-11-22",
            "labels": {"de": "Redaktioneller Hinweis", "en": "Editorial note"},
            "evidence": ["/api/v1/evidence/title-row"],
        }
        doc = record_graph(
            self.record,
            [self.edge],
            1,
            next_url="/version/1/api/v1/entities/4039020/ontology?cursor=1",
            editorial_notes=[note],
        )
        (rel,) = [n for n in doc["@graph"] if n["@type"] == "mxp:Relationship"]
        self.assertTrue(rel["mxp:subject"]["@id"].endswith("/5419020"))
        self.assertEqual(rel["mxp:termStatus"], "unspecified")
        (annotation,) = [n for n in doc["@graph"] if n["@type"] == "oa:Annotation"]
        self.assertEqual(annotation["dct:issued"]["@value"], "2026-11-22")
        self.assertNotIn("mxp:object", annotation)
        self.assertEqual(annotation["oa:hasTarget"][0]["@id"], ORIGIN + "/id/5429020")
        self.assertTrue(doc["@graph"][-1]["hydra:next"]["@id"].endswith("cursor=1"))

    def test_unresolved_target_significant_whitespace_and_source_evidence(self):
        self.record["id"] = " c0132 "
        self.edge["object"] = {"id": "missing target"}
        doc = record_graph(self.record, [self.edge], 2)
        self.assertTrue(any(n["@id"].endswith("/%20c0132%20") for n in doc["@graph"]))
        (rel,) = [n for n in doc["@graph"] if n["@type"] == "mxp:Relationship"]
        self.assertEqual(rel["mxp:unresolvedObject"], "missing target")
        self.assertNotIn("mxp:object", rel)
        self.assertTrue(
            rel["prov:wasDerivedFrom"][0]["@id"].startswith(ORIGIN + "/version/2/api/v1/evidence/")
        )
        self.assertTrue(all(len(s["commit"]) == 40 for s in descriptor()["schema_release"]))
        with self.assertRaises(ValueError):
            record_graph(self.record, [], None)
