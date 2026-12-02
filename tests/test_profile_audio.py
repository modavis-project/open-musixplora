"""Keep the paired listening examples and their credits intact on both sites."""
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest

import guides


class AudioElements(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tracks = []
        self.sources = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == 'audio':
            self.tracks.append(attributes)
        if tag in ('audio', 'source') and attributes.get('src'):
            self.sources.append(attributes['src'])


class ProfileAudioTests(unittest.TestCase):
    def test_record_presentations_keep_listening_copies_distinct_from_historical_scans(self):
        for lang in ('de', 'en'):
            for static, prefix in ((False, '/web/'), (True, './')):
                with self.subTest(lang=lang, static=static):
                    organ = guides.record_media(lang, '4013925', 1, static=static)
                    tracks = AudioElements(organ)
                    self.assertEqual(set(tracks.sources), {prefix + name for name in guides.ORGAN_SAMPLES})
                    self.assertIn(prefix + 'kinoorgel-recordings.json', organ)
                    self.assertIn('https://doi.org/10.5281/zenodo.22147176', organ)
                    self.assertIn('CC BY-SA 4.0', organ)
                    roll = guides.record_media(lang, '4039020', 1, static=static)
                    self.assertIn('5419020', roll)
                    self.assertIn('5429020', roll)
                    self.assertNotIn('<img', roll)
                    self.assertNotIn('<audio', roll)
        self.assertEqual(guides.record_media('de', '4013925', 2), '')
        self.assertEqual(guides.record_media('de', 'unknown', 1), '')

    def test_both_deliveries_use_the_credited_recordings(self):
        assets = Path(guides.__file__).with_name('web')
        provenance = json.loads((assets / 'kinoorgel-recordings.json').read_bytes())
        self.assertEqual(provenance['attribution']['license'], 'CC BY-SA 4.0')
        self.assertEqual(provenance['instrument']['original_id'], '4013925')
        self.assertEqual({item['played_midi_note'] for item in provenance['samples']}, {60})
        self.assertEqual({item['sounding_midi_note'] for item in provenance['samples']}, {48, 60})
        self.assertEqual({item['file'] for item in provenance['samples']}, set(guides.ORGAN_SAMPLES))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            guides.export_static(root)
            for item in provenance['samples']:
                original = (assets / item['file']).read_bytes()
                self.assertEqual(len(original), item['bytes'])
                self.assertEqual(hashlib.sha256(original).hexdigest(), item['sha256'])
                self.assertTrue(original.startswith(b'OggS') and b'OpusHead' in original[:64])
                self.assertEqual(original, (root / item['file']).read_bytes())
            for lang in ('de', 'en'):
                live = guides.render(lang, 'digital-music-cultures')
                portable = (root / 'guides' / lang / (guides.ESSAY_SLUGS[lang] + '.html')).read_text()
                for page, prefix in [(live, '/web/'), (portable, '../../')]:
                    audio = AudioElements(page)
                    self.assertEqual(len(audio.tracks), 2)
                    self.assertEqual(set(audio.sources), {prefix + filename for filename in guides.ORGAN_SAMPLES})
                    self.assertTrue(all('controls' in a and 'autoplay' not in a for a in audio.tracks))
                    self.assertIn(provenance['attribution']['license_url'], page)
            self.assertEqual((root / 'kinoorgel-recordings.json').read_bytes(),
                             (assets / 'kinoorgel-recordings.json').read_bytes())
