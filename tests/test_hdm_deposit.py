"""Edition-specific guarantees beyond the upstream HDM conformance tests."""

import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


@unittest.skipUnless(importlib.util.find_spec('hdm'), 'install ops/requirements-hdm.txt for release tests')
class EditionHDMTests(unittest.TestCase):
    def test_collection_preserves_ids_and_native_types(self):
        from ops.prepare_hdm import NAMESPACE, collection_rows

        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'locator.gz'
            keys = ('B2817', 'b2817', 'c0132 ')
            with gzip.open(path, 'wt', encoding='utf-8') as out:
                for key in keys:
                    row = {'id': key, 'type': 'Person', 'bytes': 3, 'archive': 'records-0001.zip',
                           'member': 'records/' + key + '.json', 'sha256': hashlib.sha256(b'{}\n').hexdigest()}
                    out.write(json.dumps(row) + '\n')
            rows = list(collection_rows(path, {'records-0001.zip': 3}, {'Person': 3}))
            self.assertEqual([(row['namespace'], row['id']) for row in rows], [(NAMESPACE, key) for key in keys])
            self.assertTrue(all(row['memberBytes'] == '3' for row in rows))
            with self.assertRaisesRegex(ValueError, 'cover'):
                list(collection_rows(path, {'records-0001.zip': 2}, {'Person': 3}))

    def test_rebuild_uses_the_same_legacy_pins_without_a_hash_cycle(self):
        from ops.prepare_hdm import DESCRIPTOR, GROUPS, INDEX, INVENTORY, START, original_pins, revised_inventory

        reference = json.loads((Path(__file__).resolve().parents[1] / 'edition/1/files.json').read_bytes())
        preservation = [{'filename': name, 'sha256': 'a' * 64, 'bytes': 10, 'checksum': 'md5:' + 'b' * 32}
                        for name in (INDEX, START)]
        revised = revised_inventory(reference, preservation)
        self.assertEqual(original_pins(revised), original_pins(reference))
        self.assertEqual(revised, revised_inventory(revised, list(reversed(preservation))))
        self.assertEqual(revised['excluded_from_inventory'], [INVENTORY, DESCRIPTOR])
        self.assertEqual({row['filename'] for row in revised['preservation_files']}, {INDEX, START})
        for group in GROUPS:
            self.assertEqual(reference[group], revised[group])


class FrozenDescriptorTests(unittest.TestCase):
    def test_graph_preserves_all_credited_people_and_the_dated_directory(self):
        from edition_credits import ORCID, SOURCE, credits_schema, hdm_credits, responsibilities

        source = responsibilities()["source_catalogue"]
        people = source["people"]
        root, nodes, _ = hdm_credits()
        graph = {node["@id"]: node for node in nodes}
        self.assertEqual(root["creator"]["@id"], ORCID)
        self.assertEqual(len(nodes), len(graph))
        subject = graph["#leipzig-musixplora"]
        self.assertEqual(graph[subject["editor"]["@id"]]["name"], "Josef Focht")
        names = {graph[item["@id"]]["name"] for item in subject["contributor"]}
        self.assertEqual(len(names), 51)
        self.assertEqual(names, {p["name"] for p in people if p["role"] == "source_project_contributor"})
        self.assertEqual(names, {p["name"] for p in credits_schema()["source"]["contributor"]})
        self.assertTrue({"Peng Li", "Si Li", "Shafagh Aghaei", "Fojan Gharibnejad"} <= names)
        self.assertNotIn("Dominik Ukolov", names)
        self.assertEqual([graph[v["@id"]]["name"] for v in graph[SOURCE]["mentions"]], source["team_as_listed"])

        descriptor = Path(__file__).resolve().parents[1] / "edition/1/ro-crate-metadata.json"
        frozen = {node["@id"]: node for node in json.loads(descriptor.read_bytes())["@graph"]}
        for ident, current in graph.items():
            for field, value in current.items():
                self.assertEqual(frozen[ident][field], value, f"{ident} {field}")

    def test_official_dates_and_series_scope(self):
        from edition_dates import EXPECTED_FREQUENCY, PUBLICATION_DATE, SOURCE_DATA_CUTOFF, SNAPSHOT_ISSUED

        directory = Path(__file__).resolve().parents[1] / 'edition/1'
        read = lambda filename: json.loads((directory / filename).read_bytes())
        nodes = {item['@id']: item for item in read('ro-crate-metadata.json')['@graph']}
        inventory = read('files.json')
        self.assertEqual(read('edition.json'), inventory['edition'])
        self.assertEqual(inventory['edition']['issued'], PUBLICATION_DATE)
        self.assertEqual(inventory['source_data_cutoff'], SOURCE_DATA_CUTOFF)
        self.assertEqual(inventory['expected_frequency'], EXPECTED_FREQUENCY)
        self.assertEqual(nodes['./']['datePublished'], PUBLICATION_DATE)
        for key in ('./', '#edition'):
            edition = nodes[key]
            self.assertEqual(edition['dct:issued'], PUBLICATION_DATE)
            cutoff = nodes[edition['additionalProperty']['@id']]
            self.assertEqual((cutoff['propertyID'], cutoff['value']), ('source_data_cutoff', SOURCE_DATA_CUTOFF))
            series = nodes[edition['isPartOf']['@id']]
            self.assertEqual(series['dct:accrualPeriodicity']['@id'],
                             'http://publications.europa.eu/resource/authority/frequency/ANNUAL')
        self.assertEqual(read('edition-snapshot.json')['edition']['issued'], SNAPSHOT_ISSUED)

    def test_primary_entry_and_component_graphs_are_physical_deposit_files(self):
        root = Path(__file__).resolve().parents[1] / 'edition/1'
        descriptor = (root / 'ro-crate-metadata.json').read_bytes()
        pins = json.loads((root / 'descriptor-pins.json').read_bytes())
        self.assertEqual(hashlib.sha256(descriptor).hexdigest(), pins['ro-crate-metadata.json'])
        nodes = {node['@id']: node for node in json.loads(descriptor)['@graph']}
        edition = nodes['./']
        assets = {part['@id'] for part in edition['hasPart']}
        self.assertEqual(len(assets), 69)
        self.assertNotIn('ro-crate-metadata.json', assets)
        self.assertEqual(nodes[edition['mainEntity']['@id']]['mainEntity']['@id'], 'hdm-collection-index.jsonl.gz')
        self.assertEqual(len(nodes['hdm-collection-index.jsonl.gz']['about']), 31)
        inventory = (root / 'files.json').read_bytes()
        self.assertEqual(hashlib.sha256(inventory).hexdigest(), nodes['EDITION-1-FILES.json']['sha256'])
        for profile in ('cidoc-crm', 'modavis-on-omaro'):
            rep = nodes['#kinoorgel-' + profile]
            member = nodes[rep['mainEntity']['@id']]
            self.assertEqual(rep['about']['@id'], '#kinoorgel')
            self.assertIn('hdm:ArchiveMember', member['@type'])
            self.assertIn(member['isPartOf']['@id'], assets)
            self.assertTrue(member['hdm:memberPath'].startswith('data/'))
