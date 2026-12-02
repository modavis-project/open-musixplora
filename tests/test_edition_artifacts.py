import gzip
import hashlib
import json
import shutil
from pathlib import Path
import tempfile
import unittest
import zipfile

from build_portable_records import json_bytes, write_blocks
from build_record_files import build, member_path
from build_static_site import detach
from edition_artifacts import LOCATIONS, SCHEMA, SNAPSHOT, retain_history, snapshot, write_locations
from ops.prepare_zenodo import file_entry, snapshot_entries
from portable_records import FORMAT, PortableRecords
from release_stream import digest


class EditionArtifactsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.out = self.root / 'overlay'
        self.out.mkdir()
        self.edition = {'id': 'ed-demo', 'number': 1, 'issued': '2026-11-20'}
        ids = [' A', 'A', 'a', 'a ']
        self.records = {key: json_bytes({'profile': {'id': key, 'type': 'Person'}}) for key in ids}
        archive = self.root / 'records.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            blocks = write_blocks(stream, 'records', self.records.items(), target_size=40)
        self.index = self.root / 'index.json'
        self.index.write_bytes(json_bytes({'format': FORMAT, 'edition': self.edition, 'metadata': {},
            'archive': {'name': 'records.zip', 'bytes': archive.stat().st_size, 'sha256': digest(archive)},
            'counts': {'records': len(ids), 'evidence': 0}, 'blocks': {'records': blocks, 'evidence': []}}))
        self.pin = digest(self.index)
        build(self.index, self.root / 'native', index_sha256=self.pin, count_limit=2)
        self.native = self.root / 'native/native-manifest.json'
        with PortableRecords(self.index) as reader:
            detach(reader, self.root / 'blocks')

    def test_exact_bytes_types_and_corruption(self):
        result = write_locations(self.root, self.out, self.pin)
        self.assertEqual(result['types'], {'Person': 4})
        with gzip.open(self.out / LOCATIONS) as stream:
            rows = [json.loads(line) for line in stream]
        self.assertEqual([row['id'] for row in rows], list(self.records))
        for row in rows:
            with zipfile.ZipFile(self.root / 'native' / row['archive']) as archive:
                raw = archive.read(row['member'])
            self.assertEqual(row['member'], member_path(row['id']))
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row['sha256'])
        self.assertEqual(len(set(row['member'].casefold() for row in rows)), 4)
        target = self.root / 'damaged'
        target.mkdir()
        (self.root / 'native/records-0002.zip').write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError, 'verification failed'):
            write_locations(self.root, target, self.pin)

    def test_publication_bundle_checks_and_annotation_revisions(self):
        locator = write_locations(self.root, self.out, self.pin)
        note = {'id': 'https://example.org/annotations/note', 'issued': '2026-11-22',
                'source_edition': 1, 'source_fingerprint': 'ed-demo'}
        (self.root / 'annotations').mkdir()
        (self.root / 'annotations/note.json').write_bytes(json_bytes(note))
        (self.root / 'editorial-annotations.json').write_bytes(json_bytes({'edition': 'ed-demo', 'notes': [note]}))
        standalone = ['vocabulary.json', 'external-concordance.csv.gz', 'relationships.nt.gz', 'place-snapshot.zip']
        for name in [*standalone, 'edition-description.json', 'ontology-profile.json', 'ontology-export.pyz']:
            (self.root / name).write_bytes(b'{}')
        summary = snapshot(self.root, self.out, self.pin, locator)
        raw = (self.out / SNAPSHOT).read_bytes()
        self.assertEqual((self.out / summary['immutablePath']).read_bytes(), raw)
        description = json.loads(raw)
        frozen = description['annotations'][0]
        self.assertEqual(frozen['issued'], '2026-11-22')
        self.assertEqual(frozen['sourceEditionIssued'], '2026-11-20')
        self.assertEqual(digest(self.out / frozen['path']), frozen['sha256'])
        files = [file_entry(self.root / name) for name in standalone] + [file_entry(self.index), file_entry(self.native)]
        entries = snapshot_entries(self.out / SNAPSHOT, self.native, self.index, files)
        self.assertIn(LOCATIONS, {row['filename'] for row in entries})
        with zipfile.ZipFile(self.out / description['componentBundle']['path']) as archive:
            self.assertEqual(archive.read(frozen['path']), (self.root / 'annotations/note.json').read_bytes())
        revised = self.root / 'revised'
        revised.mkdir()
        for name in (SCHEMA, LOCATIONS):
            shutil.copyfile(self.out / name, revised / name)
        note['issued'] = '2026-11-25'
        (self.root / 'annotations/note.json').write_bytes(json_bytes(note))
        (self.root / 'editorial-annotations.json').write_bytes(json_bytes({'edition': 'ed-demo', 'notes': [note]}))
        updated = snapshot(self.root, revised, self.pin, locator)
        self.assertNotEqual(summary['sha256'], updated['sha256'])
        retain_history(self.out, revised)
        self.assertEqual((revised / summary['immutablePath']).read_bytes(), raw)
        self.assertEqual((revised / frozen['path']).read_bytes(), (self.out / frozen['path']).read_bytes())
        (self.out / SCHEMA).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'differs from the snapshot'):
            snapshot_entries(self.out / SNAPSHOT, self.native, self.index, files)
        shutil.copyfile(revised / SCHEMA, self.out / SCHEMA)
        (self.out / LOCATIONS).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'differs from the snapshot'):
            snapshot_entries(self.out / SNAPSHOT, self.native, self.index, files)
