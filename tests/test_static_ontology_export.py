import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from portable_records import digest
from static_ontology_export import export


class Edition:
    def __init__(self, root, pin):
        self.index = {'edition': {'id': 'edition-a', 'number': 1}, 'blocks': {'records': []}}
    def __enter__(self):
        return self
    def __exit__(self, *_):
        pass
    def get(self, key):
        return {'profile':{'id': key, 'type':'Entity', 'label':key}, 'relationships':[]}


class PortableOntologyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.inventory = self.root/'editorial-annotations.json'
        self.config = self.root/'site.json'
        self.write('edition-a')

    def write(self, edition_id):
        data = json.dumps({'edition':edition_id,'notes':[]}).encode()
        self.inventory.write_bytes(data)
        self.config.write_text(json.dumps({'edition':{'number':1,'id':'edition-a'},'indexSha256':'a'*64,'editorialNotesSha256':digest(data)}))

    @patch('static_ontology_export.StaticEdition', Edition)
    def test_unusual_id_remains_distinct_and_archive_must_match(self):
        graph = next(export(self.root, 'B2817 '))
        self.assertTrue(any(node.get('core:identifierValue') == 'B2817 ' for node in graph['@graph']))
        self.assertFalse(list(export(self.root, None)))
        self.write('another-edition')
        with self.assertRaisesRegex(ValueError, 'another edition'):
            list(export(self.root, 'B2817'))
        self.inventory.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            list(export(self.root, 'B2817'))
