"""Edition examples, language navigation and Portable guide links."""
import contextlib
import gzip
import io
import json
from html.parser import HTMLParser
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

import guides


class Document(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.hrefs = []
        self.headings = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            self.hrefs.append(attrs['href'])
        if tag in ('h1', 'h2'):
            self.headings.append(tag)


class GuideTests(unittest.TestCase):
    def test_all_public_pages_are_paired(self):
        self.assertEqual(set(guides.PAGES), set(guides.INTRO))
        self.assertEqual(set(guides.PAGES), set(guides.CONTENT))
        for lang in ('de', 'en'):
            hub = Document(guides.render(lang))
            for slug in guides.PAGES:
                markup = guides.render(lang, slug)
                doc = Document(markup)
                self.assertIn(guides.title(lang, slug), markup)
                self.assertNotIn('Focht', markup)
                self.assertEqual(doc.headings.count('h1'), 1)
                if slug:
                    self.assertIn('/' + lang + guides.guide_path(lang, slug), hub.hrefs)
                    self.assertIn(f'/{lang}/guides', doc.hrefs)
        with self.assertRaises(KeyError):
            guides.render('de', 'unregistered')
        with self.assertRaises(ValueError):
            guides.render('fr')

    def test_portable_guides_link_to_real_files_without_javascript(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'version' / '1'
            guides.export_static(root, preview=True)
            for file in ('index.html', 'record.html', 'native/index.html', 'place-snapshot.zip', 'samples/4039020.profile.jsonld', 'ontology-profile.json'):
                path = root / file
                path.parent.mkdir(exist_ok=True)
                path.touch()
            files = sorted((root/'guides').rglob('*.html'))
            self.assertEqual(len(files), (len(guides.PAGES) + 1) * 2)
            for path in files:
                with self.subTest(path=path):
                    markup = path.read_text()
                    doc = Document(markup)
                    self.assertIn('openMusiXplora Portable', markup)
                    self.assertIn('https://musixplora.modavis.org/' + path.parent.name + '/guides', markup)
                    if path.stem != guides.ESSAY_KEY:
                        self.assertNotIn('<script', markup)
                    lang = path.parent.name
                    other = 'en' if lang == 'de' else 'de'
                    key = guides.guide_key(path.stem) if path.stem != 'index' else ''
                    other_name = (guides.public_slug(other, key) or 'index') + '.html'
                    self.assertIn('../' + other + '/' + other_name, doc.hrefs)
                    if path.stem == guides.ESSAY_KEY:
                        target = guides.public_slug(lang, key) + '.html'
                        canonical = '<link rel="canonical" href="' + target + '">'
                        self.assertIn(canonical, markup)
                        self.assertIn('location.search + location.hash', markup)
                        self.assertNotIn('<audio', markup)
                        for chapter in ('kinoorgel', 'platten', 'erhu', 'werkstatt'):
                            self.assertIn(target + '#' + chapter, doc.hrefs)
                        self.assertIn('<audio', (path.parent / target).read_text())
                    for href in doc.hrefs:
                        address = urlsplit(href)
                        if not address.netloc and address.path:
                            self.assertTrue((path.parent/unquote(address.path)).is_file(), href)

    def test_published_guide_has_no_preview_bar_and_examples_remain_edition_pinned(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)/'version'/'2'
            guides.export_static(root, edition_number=2)
            markup = (root/'guides/en/api-relationships.html').read_text()
            self.assertNotIn('Simulated URL', markup)
            self.assertIn('../../../../record.html?lang=en&amp;edition=1&amp;id=s4164', markup)
            self.assertIn('https://musixplora.modavis.org/version/1/api/v1/', markup)

    def test_recipe_reads_all_pages_and_keeps_direction(self):
        base = 'https://musixplora.modavis.org'
        first = '/version/1/api/v1/entities/s4164/relationships?limit=3'
        next_url = '/version/1/api/v1/entities/s4164/relationships?limit=3&cursor=3&release=mxp-sample'
        def row(subject, obj, role):
            return {'subject': {'id': subject}, 'object': {'id': obj}, 'source_role': role,
                    'controlled_term': {'id': '/vocab/relationship-type/6'}}
        pages = {base+first: {'items': [row('xxxx', 's4164', 'LehrerInnen und AusbilderInnen')], 'next': next_url},
                 base+next_url: {'items': [row('s4164', 's3186', 'SchülerInnen und Lehrlinge'), {'type': 'catalogue_link'}]}}
        output = io.StringIO()
        with patch('urllib.request.urlopen', side_effect=lambda url, timeout: io.BytesIO(json.dumps(pages[url]).encode())) as request, contextlib.redirect_stdout(output):
            exec(guides.RELATION_CODE, {})
        self.assertEqual(request.call_count, 2)
        self.assertEqual(output.getvalue().splitlines(), ['xxxx s4164 LehrerInnen und AusbilderInnen', 's4164 s3186 SchülerInnen und Lehrlinge'])

    def test_archive_recipes_run_unchanged(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder):
            record = {'profile': {'id':'s4164','label':'Johann Heinrich Silbermann'}, 'relationships':[{}] * 9}
            data = json.dumps(record).encode()
            with gzip.open('catalogue.jsonl.gz', 'wb') as out:
                out.write(data + b'\n')
            with ZipFile('records-0030.zip', 'w') as out:
                out.writestr('records/1b/s4164.json', data)
            for script in (guides.BASE_CODE, guides.OFFLINE_CODE):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    exec(script, {})
                self.assertEqual(output.getvalue().strip(), 'Johann Heinrich Silbermann 9')
