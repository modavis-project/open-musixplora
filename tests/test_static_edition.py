import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from build_static_site import binding, detach
from portable_records import PortableRecords
from static_editions_reader import StaticEdition
from test_portable_records import fixture


class StaticEditionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        index = fixture(self.folder)
        data = json.loads(index.read_bytes())
        data['metadata'] = {}
        index.write_text(json.dumps(data))
        self.reader = StaticEdition(self.folder)
        with PortableRecords(index) as portable:
            detach(portable, self.folder/'blocks')

    def test_exact_ids_evidence_and_byte_exact_archive_recovery(self):
        with PortableRecords(self.folder/'index.json') as zip_reader:
            for key, kind in [(' A','records'), ('B','records'), ('b','records'), ('b ','records'), ('ev-0','evidence')]:
                self.assertEqual(self.reader.get_bytes(key, kind), zip_reader.get_bytes(key, kind))
        path = self.folder/'reconstructed.zip'
        self.reader.restore_zip(path)
        self.assertEqual(path.read_bytes(), (self.folder/'records.zip').read_bytes())
        with self.assertRaises(FileExistsError):
            self.reader.restore_zip(path)

    def test_damaged_block_and_damaged_headers(self):
        block = self.reader.index['blocks']['records'][0]
        path = self.folder/'blocks'/(block['member']+'.deflate')
        original = path.read_bytes()
        path.write_bytes(original[:-1])
        with self.assertRaises(ValueError):
            self.reader.get(' A')
        path.write_bytes(original)
        headers = self.folder/'blocks/zip-structure.bin'
        data = headers.read_bytes()
        headers.write_bytes(b'X'+data[1:])
        output = self.folder/'broken.zip'
        with self.assertRaises(ValueError):
            self.reader.restore_zip(output)
        self.assertFalse(output.exists())

    def test_deposit_binding_rejects_different_editions(self):
        proof = self.folder/'binding.json'
        proof.write_text(json.dumps({'edition':'ed-a', 'record_id':'123', 'version_doi':'10.5281/zenodo.123', 'native_manifest_sha256':'e'*64}))
        self.assertEqual(binding(proof,'e'*64,{'id':'ed-a'})['mode'], 'zenodo')
        with self.assertRaises(ValueError):
            binding(proof,'e'*64,{'id':'ed-b'})
        with self.assertRaises(ValueError):
            binding(proof,'1'*64,{'id':'ed-a'})
