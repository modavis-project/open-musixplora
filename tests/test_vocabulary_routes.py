"""The term page and canonical concept URI both expose the edition's RDF."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

from build_static_site import write_vocabulary_graphs
from catalogue import Catalogue, ORIGIN
from editions import Registry
from ops.publication import bootstrap
from ops.qualify_static_site import qualify_vocabulary
from test_editions import bundle, running
from vocabulary import list_concepts
from vocabulary_rdf import concept_graph_path


class VocabularyRoutes(unittest.TestCase):
    def test_link_and_negotiated_response_with_real_relationship_term(self):
        term = next(c for c in list_concepts() if c["id"] == "/vocab/relationship-type/7")
        with TemporaryDirectory() as directory:
            archive = Path(directory)
            release = bundle(archive, 1)
            (release / "vocabulary-data.json").write_text(json.dumps([term]), encoding="utf-8")
            from editions import Edition
            edition = Edition.read(release)
            (release / "edition.json").write_text(
                json.dumps({"id": edition.id, "number": 1, "issued": "2026-11-20"}), encoding="utf-8"
            )
            release = release.rename(archive / edition.id)
            bootstrap(archive, edition.id)
            catalogue = Catalogue(release)
            registry = Registry(catalogue, archive)
            pinned_path = "/version/1" + term["id"]
            api = "/version/1/api/v1" + term["id"]
            rdf = api + "?format=jsonld"

            with running(catalogue, registry) as request:
                for lang in ("en", "de"):
                    status, _, markup = request("/version/1/" + lang + term["id"], accept="text/html")
                    self.assertEqual(status, 200)
                    label = "Vocabulary graph" if lang == "en" else "Vokabulargraph"
                    self.assertIn(f'href="{rdf}">{label} (JSON-LD)</a>'.encode(), markup)
                    self.assertIn(f'type="application/ld+json" href="{rdf}"'.encode(), markup)
                    self.assertIn(b"SKOS-XL", markup)
                status, headers, _ = request(pinned_path, accept="application/ld+json")
                self.assertEqual((status, headers["Location"]), (303, rdf))
                status, headers, payload = request(rdf)
                self.assertEqual((status, headers["Content-Type"]), (200, "application/ld+json"))
                self.assertEqual(headers["X-Catalogue-Edition"], edition.id)
                by_id = {n["@id"]: n for n in json.loads(payload)["@graph"]}
                concept = by_id[ORIGIN + term["id"]]
                self.assertEqual(concept["@type"], "skos:Concept")
                self.assertEqual(concept["skos:notation"], "7")
                self.assertEqual(
                    by_id[ORIGIN + pinned_path + "#german-label"]["xl:literalForm"],
                    {"@value": "Arbeitsumfeld", "@language": "de"},
                )
                status, headers, negotiated = request(api, accept="application/ld+json")
                self.assertEqual((status, headers["Vary"], negotiated), (200, "Accept", payload))
                status, headers, native = request(api + "?format=json", accept="application/ld+json")
                self.assertEqual(status, 200)
                self.assertTrue(headers["Content-Type"].startswith("application/json"))
                self.assertEqual(json.loads(native)["labels"], term["labels"])
                self.assertEqual(request(api + "?format=turtle")[0], 400)

    def test_portable_files_match_the_frozen_concepts_and_qualify(self):
        vocabulary = list_concepts()
        terms = [next(term for term in vocabulary if term["id"] == identifier) for identifier in (
            "/vocab/work-form/3.1.", "/vocab/object-property/%C3%9CBL", "/vocab/contribution-role/04.",
        )]
        payload = json.dumps(terms).encode("utf-8")
        reader = SimpleNamespace(index={"metadata": {"edition-vocabulary.json": "vocabulary"}}, member=lambda _: payload)
        config = {"vocabularyGraphCount": len(terms), "edition": {"number": 1}}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "discovery").mkdir()
            (root / "discovery/vocabulary.json.gz").write_bytes(gzip.compress(payload))
            write_vocabulary_graphs(root, terms, 1)
            self.assertEqual(qualify_vocabulary(root, config, reader), {"verified_vocabulary_graphs": 3})
            for i, term in enumerate(terms):
                path = root / concept_graph_path(term["id"])
                self.assertRegex(path.name, r"^[0-9a-f]{64}\.jsonld$")
                graph = json.loads(path.read_bytes())["@graph"]
                node = next(item for item in graph if item["@id"] == ORIGIN + term["id"])
                self.assertEqual(node["@type"], "skos:Concept")
                self.assertEqual("xl:prefLabel" in node, i < 2)
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "Vocabulary graph differs"):
                qualify_vocabulary(root, config, reader)
