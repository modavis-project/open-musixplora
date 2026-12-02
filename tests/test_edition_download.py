import hashlib
from http import HTTPStatus
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from ops import edition_download as ed


class TestEditionDownload(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = ed.ROOT / 'edition/1'
        ed.check_public.cache_clear()
        self.addCleanup(ed.check_public.cache_clear)
        ed.check_draft.cache_clear()
        self.addCleanup(ed.check_draft.cache_clear)

    def test_inventory_and_actual_public_url(self):
        rows = ed.inventory()
        self.assertEqual(len(rows), 68)
        self.assertEqual(ed.entry(ed.INVENTORY_NAME)['sha256'], hashlib.sha256(ed.INVENTORY_FILE.read_bytes()).hexdigest())
        self.assertEqual(ed.zenodo.content_url(ed.RECORD_ID, 'catalogue.sqlite.gz'),
                         'https://zenodo.org/api/records/24567547/files/catalogue.sqlite.gz/content')
        for filename in ('dataset.json', 'place-snapshot-manifest.json', 'edition-snapshot.json', 'record-location.schema.json'):
            self.assertEqual(ed.verify_file(self.source / filename, ed.entry(filename)), self.source / filename)

    def test_offline_copy_reuse_and_integrity(self):
        with patch.object(ed, 'check_public', side_effect=AssertionError('unexpected network')):
            result = ed.fetch('dataset.json', self.root, self.source)
            self.assertEqual(result.read_bytes(), (self.source / 'dataset.json').read_bytes())
            self.assertEqual(result, ed.fetch('dataset.json', self.root))
            result.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError, 'size'):
                ed.fetch('dataset.json', self.root, self.source)

    def test_partial_or_wrong_download_does_not_create_output(self):
        filename = 'dataset.json'
        with patch.object(ed, 'check_public', return_value=True), patch.object(ed.zenodo, 'get', side_effect=lambda url: BytesIO(b'incomplete')), patch('time.sleep'):
            with self.assertRaisesRegex(ValueError, 'length or SHA-256'):
                ed.fetch(filename, self.root)
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaisesRegex(ValueError, 'Unknown'):
            ed.fetch('../other', self.root)

    def test_disconnected_download_restarts_with_an_empty_temporary_file(self):
        raw = (self.source / 'dataset.json').read_bytes()

        class Interrupted(BytesIO):
            def read(self, size):
                if self.tell():
                    raise ConnectionResetError("connection interrupted")
                return super().read(12)

        with (patch.object(ed, 'check_public', return_value=True),
              patch.object(ed.zenodo, 'get', side_effect=[Interrupted(raw), BytesIO(raw)]) as opened,
              patch('time.sleep') as wait):
            self.assertEqual(ed.fetch('dataset.json', self.root).read_bytes(), raw)
            self.assertEqual(opened.call_count, 2)
            wait.assert_called_once_with(1)
        self.assertEqual([p.name for p in self.root.iterdir()], ['dataset.json'])

    def test_retry_respects_provider_delay_and_does_not_retry_permanent_failures(self):
        for headers, expected in (({'Retry-After': '4'}, 4), ({'X-RateLimit-Reset': '103'}, 3),
                                  ({'Retry-After': 'Thu, 01 Jan 1970 00:01:47 GMT'}, 7)):
            failure = HTTPError('https://zenodo.org', 429, 'rate limit', headers, None)
            with (self.subTest(headers=headers), patch.object(ed.zenodo, 'get', side_effect=[failure, BytesIO(b'ok')]),
                  patch('time.time', return_value=100), patch('time.sleep') as wait):
                self.assertEqual(ed.zenodo.small('https://zenodo.org', 10), b'ok')
                wait.assert_called_once_with(expected)
        for code, headers in ((404, {}), (429, {'Retry-After': '121'})):
            with (self.subTest(code=code), patch.object(ed.zenodo, 'get', side_effect=HTTPError('url', code, '', headers, None)),
                  patch('time.sleep') as wait, self.assertRaises(HTTPError)):
                try:
                    ed.zenodo.small('url', 10)
                finally:
                    wait.assert_not_called()

    def test_anonymous_binding_refuses_draft_or_changed_public_inventory(self):
        failure = HTTPError('https://zenodo.org/api/records/24567547', HTTPStatus.NOT_FOUND, 'unpublished', {}, None)
        with patch.object(ed.zenodo, 'version_metadata', side_effect=failure):
            with self.assertRaisesRegex(ValueError, 'from-dir'):
                ed.check_public()
        with patch.object(ed.zenodo, 'version_metadata'), patch.object(ed.zenodo, 'small', return_value=b'changed'):
            with self.assertRaisesRegex(ValueError, 'inventory differs'):
                ed.check_public()
        with patch.object(ed.zenodo, 'version_metadata'), patch.object(ed.zenodo, 'small', side_effect=[ed.INVENTORY_FILE.read_bytes(), ed.HDM_FILE.read_bytes()]):
            self.assertTrue(ed.check_public())

    def test_changed_hdm_root_is_refused_even_when_inventory_matches(self):
        with patch.object(ed.zenodo, 'version_metadata'), patch.object(
                ed.zenodo, 'small', side_effect=[ed.INVENTORY_FILE.read_bytes(), b'changed']):
            with self.assertRaisesRegex(ValueError, 'ro-crate-metadata'):
                ed.check_public()

    def test_owner_read_requires_the_pinned_remote_inventory(self):
        with patch.object(ed, 'draft_file', return_value=BytesIO(b'changed')):
            with self.assertRaisesRegex(ValueError, 'draft inventory differs'):
                ed.fetch('dataset.json', self.root, draft=True)
        self.assertEqual(list(self.root.iterdir()), [])
        responses = [BytesIO(ed.INVENTORY_FILE.read_bytes()), BytesIO(ed.HDM_FILE.read_bytes()), BytesIO((self.source / 'dataset.json').read_bytes())]
        with patch.object(ed, 'draft_file', side_effect=responses) as opened, patch.object(ed, 'check_public', side_effect=AssertionError):
            cached = ed.fetch('dataset.json', self.root, draft=True)
            self.assertEqual([call.args[0] for call in opened.call_args_list], [ed.INVENTORY_NAME, ed.HDM_NAME, 'dataset.json'])
            self.assertEqual(cached.read_bytes(), (self.source / 'dataset.json').read_bytes())
