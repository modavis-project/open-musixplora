import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import scholarship as s

class CommentaryTests(unittest.TestCase):
    def test_evidence_and_scope(self):
        note, = s.notes_for(s.EDITION, '4039020')
        self.assertEqual(note['kind'], 'editorial_interpretation')
        self.assertEqual(note['subject'], '5429020')
        self.assertEqual(len(set(note['evidence'])),4)
        self.assertFalse(s.notes_for(s.EDITION, '5419020'))
        self.assertFalse(s.notes_for('different-edition', '5429020'))
        with self.assertRaises(KeyError): s.annotation(s.EDITION, 'unknown')
    def test_numbered_annotation_survives_a_successor_and_a_repackaging(self):
        digest = s.ANNOTATION_REGISTER[s.EDITION][s.NOTE_KEY]
        original = s.annotation_bytes(s.EDITION, digest)
        self.assertEqual(hashlib.sha256(original).hexdigest(), digest)
        self.assertTrue(s.frozen_path(json.loads(original)).endswith(digest + '.json'))
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / (digest + '.json')).write_bytes(original)
            updated = json.loads(original)
            updated.update(source_fingerprint='successor', source_edition=2, issued='2027-05-20',
                           id='https://example.test/version/2/api/v1/annotations/later')
            newer = json.dumps(updated, ensure_ascii=False, indent=2).encode('utf-8')
            new_digest = hashlib.sha256(newer).hexdigest()
            (folder / (new_digest + '.json')).write_bytes(newer)
            with patch.object(s, 'ANNOTATION_FILES', folder), patch.dict(s.ANNOTATION_REGISTER, {'successor': {'later': new_digest}}):
                self.assertEqual(s.annotation('successor', 'later'), updated)
                self.assertEqual(s.annotation_bytes(s.EDITION, digest), original)
                with self.assertRaises(KeyError):
                    s.annotation_bytes('successor', digest)
            with TemporaryDirectory() as repackaged:
                replacement = Path(repackaged)
                (replacement / (digest + '.json')).write_bytes(newer)
                with patch.object(s, 'ANNOTATION_FILES', replacement), self.assertRaises(ValueError):
                    s.annotation(s.EDITION, s.NOTE_KEY)

    def test_basis_follows_evidence(self):
        for path, expected in [('/api/v1/evidence/abc-12','leipzig_catalogue_export'),('/version/1/api/v1/place-snapshot/places/1002679','leipzig_place_retrieval'),('/api/v1/evidence/editorial-abc','editorial_contribution')]:
            self.assertEqual(s.assertion_basis({'evidence':[path]})['origin'],expected)
        self.assertEqual(s.assertion_basis({})['origin'],'undetermined')
