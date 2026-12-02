import gzip
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ops import prepare_server as server


class ServerBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def database(self, count):
        source = self.folder / 'source.sqlite'
        from contextlib import closing
        with closing(sqlite3.connect(source)) as db, db:
            db.execute('create table meta(key text, value text)')
            db.execute('insert into meta values (?,?)', ('privacy_masked_person_records', str(count)))
        data = source.read_bytes()
        gz = self.folder / 'catalogue.sqlite.gz'
        gz.write_bytes(gzip.compress(data))
        return gz, {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

    def test_require_exact_decoded_catalogue_and_public_privacy_indicator(self):
        source, pin = self.database(22)
        server.restore_database(source, self.folder / 'correct.sqlite', pin)
        with self.assertRaisesRegex(ValueError, 'differs from Edition 1'):
            server.restore_database(source, self.folder / 'wrong.sqlite', {**pin, 'sha256': '0' * 64})

    def test_unmasked_database_is_rejected(self):
        source, pin = self.database(0)
        with self.assertRaisesRegex(ValueError, 'privacy coverage'):
            server.restore_database(source, self.folder / 'wrong.sqlite', pin)

    def test_existing_installation_is_preserved(self):
        destination = self.folder / 'site'
        destination.mkdir()
        with self.assertRaises(FileExistsError):
            server.prepare(destination)
        self.assertEqual(list(destination.iterdir()), [])

    def test_failed_install_keeps_destination_free_and_allows_retry(self):
        destination = self.folder / 'site'
        with patch.object(server, 'fetch', side_effect=ValueError('bad source')):
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, 'bad source'):
                    server.prepare(destination)
        self.assertFalse(destination.exists())
        self.assertFalse(any(self.folder.glob('.openmxp-prepare-*')))

    def test_pinned_server_register_matches_deposition(self):
        binding = server.load(server.ROOT / 'edition/1/server.json')['register']
        manifest = server.load(server.ROOT / 'edition/1/files.json')
        self.assertEqual(binding['current'], manifest['edition']['id'])
        self.assertEqual(manifest['navigator_link_revision'], server.navigator_links.RELEASE_REVISION)
        self.assertEqual(binding['editions'][binding['current']]['issued'], manifest['edition']['issued'])
        self.assertEqual(binding['editions'][binding['current']]['original_ids'], 221004)
