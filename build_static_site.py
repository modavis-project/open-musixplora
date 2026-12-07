"""Assemble a self-contained static catalogue from a verified edition. Network-free."""
import argparse
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlencode
import zipfile

import edition_artifacts
import edition_description
import guides
import ontology_profile
import navigator_links
import portable_documentation
import portable_graph_embeds
import scholarship
import place_visualization
import relationship_graph
import sound_sampling
import visualizations
from vocabulary_rdf import concept_graph, concept_graph_path, portable_vocabulary

from build_record_files import member_path
from ops import zenodo_binding
from portable_records import PortableRecords
from portable_viewer import render
from release_stream import digest
from static_editions_reader import MEMBER

SOURCE = Path(__file__).resolve().parent
UI = ('index.html', 'catalogue.css', 'catalogue.mjs', 'search.mjs', 'record-site.css', 'record-site.mjs', 'place-links.mjs', 'navigator-links.mjs', 'record-reader.mjs')
EXAMPLES = ('4013925', 's4164', '4039020', '1002679', 'a0003', 'B2817', 'b2817', '5419020', '5429020', '3000401')
DATA = {
    'relationships.nt.gz': ('Relationships (RDF N-Triples)', 'Beziehungen (RDF N-Triples)'),
    'vocabulary.json': ('Controlled vocabulary (JSON)', 'Kontrolliertes Vokabular (JSON)'),
    'external-concordance.csv.gz': ('External identifiers (CSV)', 'Externe Kennungen (CSV)'),
    'place-snapshot.zip': ('Place retrieval, July 2026 (ZIP)', 'Ortsdaten vom Juli 2026 (ZIP)'),
    'dataset.json': ('Original 2025 base export description (JSON)', 'Beschreibung des ursprünglichen Exports von 2025 (JSON)'),
}
LARGE = {
    'catalogue.jsonl.gz': ('Catalogue export (JSON Lines)', 'Katalogexport (JSON Lines)'),
    'catalogue-csv.zip': ('Catalogue tables (CSV)', 'Katalogtabellen (CSV)'),
    'catalogue.sqlite.gz': ('Catalogue database (SQLite)', 'Katalogdatenbank (SQLite)'),
    'evidence.jsonl.gz': ('Source references (JSON Lines)', 'Quellennachweise (JSON Lines)'),
}


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def linked(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)
    return dst


def new_directory(destination):
    if destination.exists():
        raise FileExistsError(f'Choose a new output directory: {destination}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=destination.parent, prefix='.static-')


def detach(reader, directory):
    """Keep every compressed member and all other ZIP bytes, with their offsets unchanged."""
    if digest(reader.source) != reader.index['archive']['sha256']:
        raise ValueError('Portable archive differs from the verified index')
    directory.mkdir()
    entries = [*reader.index['blocks']['records'], *reader.index['blocks']['evidence'], *reader.index['metadata'].values()]
    with Path(reader.source).open('rb') as archive, (directory / 'zip-structure.bin').open('xb') as structure:
        for entry in sorted(entries, key=lambda item: item['offset']):
            reader._check_bounds(entry)
            gap = entry['offset'] - archive.tell()
            if gap < 0 or not MEMBER.fullmatch(entry['member']):
                raise ValueError('Invalid block filename or overlapping extents')
            structure.write(archive.read(gap))
            compressed = archive.read(entry['compressed_bytes'])
            if len(compressed) != entry['compressed_bytes']:
                raise ValueError('Truncated compressed member')
            path = directory / (entry['member'] + '.deflate')
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as block:
                block.write(compressed)
        shutil.copyfileobj(archive, structure)


def download(path, href, labels, *, navigation=False):
    return {'href': href, 'title': dict(zip(('en', 'de'), labels)), 'bytes': path.stat().st_size,
            'sha256': digest(path), 'navigation': navigation}


def archive_downloads(directory):
    items = {
        edition_artifacts.LOCATIONS: ('Record types, ZIP members and checksums (JSON Lines, gzip)',
                                      'Eintragsarten, Archivpfade und Prüfsummen (JSON Lines, gzip)'),
        edition_artifacts.SNAPSHOT: ('Edition components and editorial revisions (JSON)',
                                     'Bestandteile der Datenausgabe und redaktionelle Fassungen (JSON)'),
        'graph-export.pyz': ('Record graph exporter (Python 3)', 'Graphdateien lokal erzeugen (Python 3)'),
    }
    return [download(directory / name, name, labels) for name, labels in items.items()]


def write_vocabulary_graphs(dest, terms, edition):
    folder = dest / "vocabulary-graphs"
    folder.mkdir()
    for term in terms:
        path = dest / concept_graph_path(term["id"])
        with path.open("x", encoding="utf-8") as file:
            json.dump(concept_graph(term, edition), file, ensure_ascii=False, separators=(",", ":"))
            file.write("\n")


def native_page(folder, manifest, *, preview=True):
    number = str(int(manifest['edition']['number']))
    strip = ""
    if preview:
        strip = f"""<div class="location"><div class="frame location-inner">
          <span id="preview-state">Lokale Vorschau · Datenausgabe {number} /
            <span lang="en">Local preview · Data edition {number}</span></span>
          <span id="preview-address">Simulierte URL / <span lang="en">Simulated URL</span> ·
            https://musixplora.modavis.org/version/{number}/native/index.html</span>
        </div></div>"""
    rows = []
    for part in manifest['shards']:
        filename = escape(part['name'])
        first, last = (escape(part[key]) for key in ('first', 'last'))
        count = f"{part['count']:,}".replace(',', '&#8239;')
        size = f"{part['bytes'] / 1e6:.1f}".replace('.', ',')
        checksum = escape(part['sha256'])
        rows.append(f"""<li>
          <div class="zip-row">
            <a class="zip-name" download href="{filename}">{filename}</a>
            <span class="meta">Kennungen / <span lang="en">IDs</span> · <bdi class="zip-ids">{first}</bdi> – <bdi class="zip-ids">{last}</bdi></span>
            <span class="meta zip-count">{count} Einträge / <span lang="en">records</span></span>
            <span class="meta zip-size">{size} MB</span>
          </div>
          <details><summary>SHA-256</summary><code class="checksum" dir="ltr" tabindex="0">{checksum}</code></details>
        </li>""")
    page = (SOURCE / 'static-site/native-directory.html').read_text(encoding='utf-8')
    html = page.replace('{{NUMBER}}', number).replace('{{PREVIEW}}', strip).replace('{{ROWS}}', ''.join(rows))
    (folder / 'index.html').write_text(html, encoding='utf-8')


def binding(path, native_hash, edition, *, index_pin=None, shards=()):
    value = json.loads(path.read_bytes())
    record = value.get('record_id')
    if (value.get('version_doi') != zenodo_binding.version_doi(record)
            or value.get('edition') != edition['id'] or value.get('native_manifest_sha256') != native_hash):
        raise ValueError('Zenodo binding must identify the exact edition, native inventory, version DOI and record')
    native = {'mode': 'zenodo', 'recordId': record, 'manifestSha256': native_hash, 'manifest': 'native/native-manifest.json'}
    if 'format' not in value and 'archive_layout' not in value:
        # Existing local receipts used the unchanged native ZIP filenames.
        return native
    if (value.get('format') != zenodo_binding.NATIVE_BINDING_FORMAT
            or value.get('edition_number') != edition['number'] or value.get('source_index_sha256') != index_pin):
        raise ValueError('Zenodo binding was issued for a different edition or index')
    _, _, layout = zenodo_binding.validate_plan({
        'format': zenodo_binding.PLAN_FORMAT, 'edition': {key: edition[key] for key in ('id', 'number')},
        'record_id': record, 'version_doi': value['version_doi'], 'archive_layout': value.get('archive_layout'),
    }, edition, [shard['name'] for shard in shards])
    if layout['mode'] == zenodo_binding.NATIVE_LAYOUT:
        native['archiveNames'] = layout['archives']
    else:
        native['mode'] = 'blocks'
    return native


def deposit_status(native):
    record = native.get('recordId')
    if record is None:
        return {'status': 'pending', 'recordId': None, 'versionDoi': None, 'archiveLayout': None}
    return {
        'status': 'verified', 'recordId': record, 'versionDoi': zenodo_binding.version_doi(record),
        'recordUrl': 'https://zenodo.org/records/' + record,
        'archiveLayout': zenodo_binding.NATIVE_LAYOUT if native['mode'] == 'zenodo' else zenodo_binding.RECORD_LAYOUT,
    }


def research_files(dest, edition_index, search, staged_edition, preview, *, version_doi=None):
    edition = edition_index['edition']
    description = edition_description.static_description(edition_index, search, staged_edition, version_doi=version_doi)
    edition_description.write_static(description, dest, preview=preview)
    guides.export_static(dest, edition['number'], preview=preview)
    write_json(dest / 'ontology-profile.json', ontology_profile.descriptor())
    with zipfile.ZipFile(dest / 'ontology-export.pyz', 'x') as bundle:
        for filename in ('public_identifiers.py', 'ontology_profile.py', 'static_editions_reader.py',
                         'portable_records.py', 'static_ontology_export.py'):
            member = '__main__.py' if filename == 'static_ontology_export.py' else filename
            info = zipfile.ZipInfo(member, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, (SOURCE / filename).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    notes = scholarship.edition_notes(edition['id'])
    inventory = dest / 'editorial-annotations.json'
    write_json(inventory, {'edition': edition['id'], 'notes': notes})
    panels = {}
    directory = dest / 'annotations'
    directory.mkdir()
    for note in notes:
        slug = note['id'].rsplit('/', 1)[-1]
        if not re.fullmatch(r'[a-z0-9-]+', slug):
            raise ValueError('Invalid editorial annotation key')
        note_path = 'annotations/' + slug + '.json'
        write_json(dest / note_path, note)
        for lang in ('en', 'de'):
            panel = scholarship.annotation_html(lang, [note],
                record_url=lambda key: 'record.html?' + urlencode({'lang': lang, 'id': key}),
                evidence_url=lambda key: 'record.html?' + urlencode({'lang': lang, 'evidence': key}),
                json_url=lambda _: note_path, frozen_url=scholarship.frozen_path)
            for key in (note['subject'], note['object']):
                panels.setdefault(key, {}).setdefault(lang, []).append(panel)
    return {'product': 'openMusiXplora Portable', 'editorialNotesSha256': digest(inventory),
            'annotationPanels': panels, 'editionDescription': 'edition-description.json', 'historicPublications': guides.HISTORIC_DOIS,
            'mediaPanels': guides.record_media_panels(edition['number'], static=True),
            'relationshipGraph': visualization_data is not None}


def assemble(downloads, discovery, output, pinned, *, zenodo=None, preview=True, previous_edition_directory=None,
             visualization_data=None):
    from static_routes import generate
    from edition_dates import public_dates
    from portable_place_links import write_portable_place_links
    with PortableRecords(downloads / 'portable/index.json', index_sha256=pinned) as reader, new_directory(output) as tmp:
        root = Path(tmp) / 'site'
        edition = reader.index['edition']
        dest = root / 'version' / str(edition['number'])
        dest.mkdir(parents=True)
        for filename in UI:
            shutil.copyfile(SOURCE / 'static-site' / filename, dest / filename)
        (dest / 'assets').mkdir()
        for photo in ('ariston-4020101.jpg', 'ariston-4020101.webp'):
            shutil.copyfile(SOURCE / 'web' / photo, dest / 'assets' / photo)
        for asset in ('landing.css', 'native-record-links.js', 'record-visualization.mjs', 'record-visualization.css',
                      'record-chronology.mjs', 'record-chronology.css', 'visualizations.css',
                      'object-history.mjs', 'object-history.css', 'sound-sampling.mjs', 'sound-sampling.css'):
            shutil.copyfile(SOURCE / 'web' / asset, dest / asset)
        for script in ('portable_records.py', 'static_editions_reader.py'):
            shutil.copyfile(SOURCE / script, dest / script)
        shutil.copyfile(downloads / 'portable/index.json', dest / 'index.json')
        (dest / 'record.html').write_text(render(pinned, static_site=True), encoding='utf-8')
        detach(reader, dest / 'blocks')
        search = json.loads((discovery / 'index.json').read_bytes())
        if (any(search['edition'][k] != edition[k] for k in ('id','number'))
                or search['total'] != reader.index['counts']['records'] or sum(search['counts'].values()) != search['total']):
            raise ValueError('Search index does not match edition')
        shutil.copytree(discovery, dest / 'discovery')
        terms = portable_vocabulary(reader)
        if len(terms) != search['vocabularyCount']:
            raise ValueError('Vocabulary count does not match the edition')
        write_vocabulary_graphs(dest, terms, edition['number'])
        inventory = downloads / 'native/native-manifest.json'
        native = json.loads(inventory.read_bytes())
        if (native['format'] != 'openMusiXplora-record-files/1' or native['source_index_sha256'] != pinned
                or native['edition'] != edition or native['records'] != search['total']
                or sum(p['count'] for p in native['shards']) != native['records']):
            raise ValueError('Native JSON inventory does not match edition')
        native_hash = digest(inventory)
        access = (
            binding(zenodo, native_hash, edition, index_pin=pinned, shards=native['shards']) if zenodo
            else {'mode': 'blocks', 'manifest': 'native/native-manifest.json', 'manifestSha256': native_hash}
        )
        deposit = deposit_status(access)
        native_dir = dest / 'native'
        native_dir.mkdir()
        shutil.copyfile(inventory, native_dir / inventory.name)
        for idx, shard in enumerate(native['shards'], start=1):
            name = shard['name']
            if name != f'records-{idx:04d}.zip':
                raise ValueError('Invalid native shard name')
            src = downloads / 'native' / name
            if src.stat().st_size != shard['bytes'] or digest(src) != shard['sha256']:
                raise ValueError(f'Wrong native ZIP: {name}')
            linked(src, native_dir / name)
        native_page(native_dir, native, preview=preview)
        downloads_ui = [download(native_dir / 'index.html', 'native/index.html',
                                 (f"All catalogue records in {len(native['shards'])} ZIP files",
                                  f"Alle Katalogeinträge in {len(native['shards'])} ZIP-Dateien"), navigation=True)]
        for name, labels in DATA.items():
            path = linked(downloads / 'edition' / name, dest / name)
            downloads_ui.append(download(path, name, labels))
        place_visualization.export_static(dest, preview=preview)
        graph_index = None
        if visualization_data is not None:
            graph_index = relationship_graph.copy_topology(visualization_data, edition['id'], dest)
            for asset in ('relationship-graph.mjs', 'relationship-graph.css', 'graph-topology.mjs', 'graph-export.mjs'):
                shutil.copyfile(SOURCE / 'web' / asset, dest / asset)
        visualizations.export_static(dest, edition['number'], preview=preview, descriptor=graph_index, record_pin=pinned)
        matrices = sound_sampling.export_static(dest, reader)
        downloads_ui.append(download(dest/'index.json', 'index.json', ('Record and evidence index (JSON)', 'Verzeichnis der Einträge und Nachweise (JSON)')))
        research = research_files(dest, reader.index, search, downloads / 'edition', preview, version_doi=deposit['versionDoi'])
        for name, labels in (
            ('edition-description.json', ('Complete data edition description (JSON)', 'Beschreibung der gesamten Datenausgabe (JSON)')),
            ('ontology-profile.json', ('MODAVIS and OMARO exchange profile (JSON)', 'Austauschprofil für MODAVIS und OMARO (JSON)')),
            ('ontology-export.pyz', ('Local JSON-LD exporter (Python 3)', 'Lokaler JSON-LD-Export (Python 3)')),
        ):
            downloads_ui.append(download(dest / name, name, labels))
        samples = {}
        graphs = {}
        (dest/'samples').mkdir()
        for key in EXAMPLES:
            try:
                data = reader.get_bytes(key)
            except KeyError:
                continue
            href = 'samples/' + member_path(key).rsplit('/', 1)[-1]
            (dest/href).write_bytes(data)
            samples[key] = href
            graph_href = href.removesuffix('.json') + '.profile.jsonld'
            record = json.loads(data)
            graph = ontology_profile.record_graph(record['profile'], record['relationships'], edition['number'],
                editorial_notes=scholarship.notes_for(edition['id'], key))
            write_json(dest / graph_href, graph)
            graphs[key] = graph_href
        locator = edition_artifacts.write_locations(dest, dest, pinned)
        edition_artifacts.snapshot(dest, dest, pinned, locator)
        if previous_edition_directory:
            edition_artifacts.retain_history(previous_edition_directory, dest)
        downloads_ui.extend(archive_downloads(dest))
        site = {**research, **edition_artifacts.site_fields(dest), 'graphSamples': graphs, 'edition': {**edition, **public_dates(edition)}, 'preview': preview, 'counts': {**reader.index['counts'], 'concepts': search['vocabularyCount']},
                'families': search['counts'], 'downloads': downloads_ui, 'samples': samples, 'vocabulary': 'vocabulary.json',
                'native': access, 'zenodo': deposit, 'vocabularyGraphCount': len(terms),
                'indexSha256': pinned, 'relationshipGraph': graph_index, 'soundSampling': matrices}
        if binding := navigator_links.export_portable(dest, edition['id'], pinned):
            site['navigatorLinks'] = binding
            href = binding['directory'] + binding['file']
            site['downloads'].append(download(dest / href, href, ('MODAVIS Navigator assignments (JSON)', 'Zuordnungen zum MODAVIS Navigator (JSON)')))
        site['placeLinks'] = write_portable_place_links(dest, pinned)
        write_json(dest / 'site.json', site)
        portable_documentation.export_static(dest, preview=preview)
        portable_graph_embeds.install(root, dest)
        generate(root, site["edition"])
        (root / '.nojekyll').touch()
        (root / '.gitattributes').write_text('* -text\n', encoding='ascii')
        files = [p for p in root.rglob('*') if p.is_file()]
        if max(p.stat().st_size for p in files) >= 100_000_000 or sum(p.stat().st_size for p in files) >= 990_000_000:
            raise ValueError('Build exceeds configured Pages distribution size budget')
        root.rename(output)
    return site


def showcase(pages, downloads, output, site):
    loose = downloads / 'native/records'
    if not loose.is_dir():
        raise ValueError('The full local showcase requires the loose native JSON distribution')
    for key in site['samples']:
        if not (downloads / 'native' / member_path(key)).is_file():
            raise ValueError(f'Missing loose original ID: {key}')
    with new_directory(output) as tmp:
        dest = Path(tmp) / 'catalogue'
        shutil.copytree(pages, dest, copy_function=linked)
        ver = dest/'version'/str(site['edition']['number'])
        relative = Path(os.path.relpath(downloads.resolve(), (output/'version'/str(site['edition']['number'])).resolve())).as_posix() + '/'
        local = {
            **site, 'downloads': list(site['downloads']),
            'native': {**site['native'], 'mode': 'loose', 'base': relative + 'native/'},
        }
        for name, labels in LARGE.items():
            local['downloads'].append(download(downloads/'edition'/name, relative+'edition/'+name, labels))
        local['downloads'].append(download(downloads/'portable/records.zip', relative+'portable/records.zip',
                                          ('Complete record and evidence archive (ZIP)', 'Gesamtarchiv der Einträge und Nachweise (ZIP)')))
        (ver/'site.json').unlink()  # Independent catalogue and compact edition configuration.
        write_json(ver/'site.json', local)
        dest.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('downloads', type=Path, help='Verified stage-downloads directory (edition, native and portable)')
    parser.add_argument('discovery', type=Path, help='Static search directory from static_search.py')
    parser.add_argument('pages', type=Path, help='New self-contained static site root')
    parser.add_argument('--index-sha256', required=True)
    parser.add_argument('--showcase', type=Path, help='Optional second site; serve with the staged downloads under a common web root')
    parser.add_argument('--previous-edition-directory', type=Path, help='Retain citations to older editorial revisions of this same edition')
    parser.add_argument('--zenodo-binding', type=Path, help='Local binding made after a verified future deposit')
    parser.add_argument('--visualization-data', type=Path, help='Directory of independently verified edition graph indexes')
    parser.add_argument('--published', action='store_true', help='Omit local preview banner when preparing a public site')
    args = parser.parse_args()
    if args.showcase and args.showcase.exists():
        parser.error('Choose a new showcase catalogue directory')
    site = assemble(args.downloads, args.discovery, args.pages, args.index_sha256, zenodo=args.zenodo_binding, preview=not args.published, previous_edition_directory=args.previous_edition_directory, visualization_data=args.visualization_data)
    if args.showcase:
        showcase(args.pages, args.downloads, args.showcase, site)
    print(f"Built static data edition {site['edition']['number']} with {site['counts']['records']:,} catalogue records.")
