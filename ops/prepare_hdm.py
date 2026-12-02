"""Build the Edition 1 HDM package offline from the approved, flat deposit files."""

import argparse
from collections import Counter
from datetime import date
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from zipfile import ZipFile

from hdm.collection import COLLECTION_PROFILE, write_index
from hdm.graph import physical_id
from hdm.package import DESCRIPTOR, build_package, member_id, write_manifest
from hdm.schema import PROFILE, validate_shacl

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from edition_credits import hdm_credits
from edition_dates import EDITION_ID, EXPECTED_FREQUENCY, PUBLICATION_DATE, SOURCE_DATA_CUTOFF

INDEX = 'hdm-collection-index.jsonl.gz'
INVENTORY = 'EDITION-1-FILES.json'
START = 'START-HERE.md'
LOCATOR = 'record-locations.jsonl.gz'
NAMESPACE = 'https://musixplora.modavis.org/id/'
EDITION_URL = 'https://musixplora.modavis.org/version/1'
GROUPS = ('source_edition_files', 'navigator_and_portable_files')
EDITION = EDITION_ID
ANNUAL = 'http://publications.europa.eu/resource/authority/frequency/ANNUAL'
EXCLUDED = [INVENTORY, DESCRIPTOR]
EXTERNAL_SNAPSHOT_FILES = {'index.json', 'native/native-manifest.json', 'vocabulary.json',
                           'external-concordance.csv.gz', 'relationships.nt.gz', 'place-snapshot.zip', LOCATOR}
RDF_MEMBERS = {'cidoc-crm': ('data/cidoc-crm/4013925.ttl', 'CIDOC CRM, Turtle', 'text/turtle'),
               'modavis-on-omaro': ('data/modon/4013925.jsonld', 'MODAVIS-ON / OMARO, JSON-LD', 'application/ld+json')}


def read_json(path):
    return json.loads(path.read_bytes())


def ref(identifier):
    return {'@id': identifier}


def inventory_entry(path):
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    with path.open('rb') as stream:
        while block := stream.read(1024 * 1024):
            sha.update(block)
            md5.update(block)
    return {'filename': path.name, 'bytes': path.stat().st_size, 'sha256': sha.hexdigest(),
            'checksum': 'md5:' + md5.hexdigest()}


def original_pins(inventory):
    if (inventory['format'] not in {f'openMusiXplora-edition-deposition/{v}' for v in (1, 2)}
            or inventory['record_id'] != 24567547 or inventory['version_doi'] != '10.5281/zenodo.24567547'
            or inventory['edition']['id'] != EDITION):
        raise ValueError('Expected the version-specific Edition 1 inventory.')
    pins = {}
    for group in GROUPS:
        for row in inventory[group]:
            name = row['filename']
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name) or name in pins or name in {*EXCLUDED, START, INDEX}:
                raise ValueError(f'Unexpected filename in source inventory: {name!r}')
            pins[name] = row
    if len(pins) != 66:
        raise ValueError('Expected 66 approved original payloads.')
    return pins


def collection_rows(path, shards, expected_types):
    by_type = Counter()
    by_shard = Counter()
    with gzip.open(path, 'rb') as stream:
        for line in stream:
            row = json.loads(line)
            if (set(row) != {'archive', 'member', 'id', 'bytes', 'sha256', 'type'} or
                    row['type'] not in expected_types or row['archive'] not in shards or
                    type(row['bytes']) is not int or row['bytes'] < 1):
                raise ValueError('Invalid native record locator entry.')
            by_type[row['type']] += 1
            by_shard[row['archive']] += 1
            yield {'namespace': NAMESPACE, 'id': row['id'], 'carrier': row['archive'],
                   'member': row['member'], 'memberBytes': str(row['bytes']), 'memberSha256': row['sha256']}
    if by_type != expected_types or by_shard != shards:
        raise ValueError('Native locator does not cover the edition families and carriers.')


def revised_inventory(source, preservation):
    return {**source, 'format': 'openMusiXplora-edition-deposition/2',
            'edition': {**source['edition'], 'issued': PUBLICATION_DATE},
            'source_data_cutoff': SOURCE_DATA_CUTOFF, 'expected_frequency': EXPECTED_FREQUENCY,
            'preservation_files': sorted(preservation, key=lambda row: row['filename']),
            'excluded_from_inventory': EXCLUDED,
            'inventory_scope': 'Stored bytes of all deposited files except EDITION-1-FILES.json and ro-crate-metadata.json. The HDM root covers this inventory and all other payloads. Obtain the root checksum independently from the repository file listing or a trusted release receipt.'}


def scope(name):
    if name.startswith('openMusiXplora-Portable-'):
        return 'portable'
    if name.endswith(('.py', '.pyz')):
        return 'software'
    if name in {INVENTORY, INDEX, START} or name in {'edition-snapshot.json', 'edition-description.json', 'graph-profiles.json', 'ontology-profile.json'}:
        return 'components'
    if name.startswith('external-concordance.'):
        return 'concordance'
    if name.startswith(('nl-', 'navigator-supplement-', 'EDITION-1-NAVIGATOR')):
        return 'navigator'
    if (name.startswith(('static-', 'openMusiXplora-Portable', 'edition-components-', 'place-snapshot')) or
            name in {START, INVENTORY, 'portable_records.py', 'record.html'} or name.endswith('.pyz')):
        return 'components'
    return 'catalogue'


def asset_options(name):
    options = {'annotations': {'hdm:rightsStatement': ref('#rights-' + scope(name))}}
    if name.endswith('.gz'):
        options['mediaType'] = 'application/gzip'
    elif name == 'SHA256SUMS' or name.endswith('-SHA256SUMS'):
        options['mediaType'] = 'text/plain'
    elif name.endswith('.html'):
        options['mediaType'] = 'text/html'
    elif name.endswith('.py'):
        options['mediaType'] = 'text/x-python'
    elif name.endswith('.pyz'):
        options['mediaType'] = 'application/octet-stream'
    if name.endswith('.zip'):
        options['inventory'] = 'opaque'
    if name.lower().endswith(('.md', '.txt')):
        options['roles'] = ['documentation']
    elif name.endswith('SHA256SUMS') or name in {INVENTORY, INDEX, LOCATOR, 'index.json'} or any(x in name for x in ('manifest', 'schema', 'snapshot.json', 'profile', 'context')):
        options['roles'] = ['metadata']
    else:
        options['roles'] = ['delivery']
    return options


def rendition(key, title, kind, entry, *, subject='#edition', parts=()):
    return {'@id': '#' + key, '@type': ['CreativeWork', 'hdm:Representation'], 'name': title,
            'about': ref(subject), 'hdm:representationType': kind, 'mainEntity': ref(entry),
            'hasPart': [ref(asset) for asset in (entry, *parts)]}


def credit_sources(stage, invoice):
    """Keep source rights at their documented scope, including the individual registers."""
    concordance = read_json(stage / 'external-concordance.json')['sources']
    supplementary = read_json(stage / ('navigator-supplement-' + invoice['navigator_link_revision'] + '.json'))
    sources = []
    for details in concordance.values():
        source = {'@id': details['uri'], '@type': 'CreativeWork', 'name': details['title'],
                  'creditText': ', '.join(details['creators']), 'license': ref(details['rights_uri'])}
        if details.get('rights_note'):
            source['description'] = details['rights_note']
        sources.append(source)
    geo = supplementary['additional_source']
    sources.append({'@id': geo['url'], '@type': 'CreativeWork', 'name': geo['title'],
                    'license': ref(geo['license'])})
    navigator = [ref('https://doi.org/' + supplementary['pod']['doi']), ref(geo['url'])]
    for key, details in sorted(supplementary['register_sources'].items()):
        source = {'@id': '#source-' + key, '@type': 'CreativeWork', 'name': details['agency'],
                  'creditText': details['attribution']}
        if details.get('terms'):
            source['description'] = details['terms']
        if details.get('url'):
            source['url'] = ref(details['url'])
        component_terms = [row['terms'] for row in details.get('source_files', []) if row.get('terms')]
        if component_terms:
            source['usageInfo'] = list(dict.fromkeys(component_terms))
        sources.append(source)
        navigator.append(ref(source['@id']))
    return sources, {'concordance': [ref(d['uri']) for d in concordance.values()], 'navigator': navigator}


def portable_renditions(stage, key):
    with ZipFile(stage / key) as archive:
        names = set(archive.namelist())
        vocabulary = (stage / 'vocabulary.json').read_bytes()
        if archive.read('version/1/vocabulary.json') != vocabulary:
            raise ValueError('Portable distributes a different vocabulary from the deposited registry.')
        concepts = json.loads(vocabulary)
        folder = 'version/1/vocabulary-graphs/'
        paths = {folder + hashlib.sha256(term['id'].encode()).hexdigest() + '.jsonld' for term in concepts}
        if not paths or paths != {name for name in names if name.startswith(folder) and name.endswith('.jsonld')}:
            raise ValueError('Portable concept graphs do not cover the deposited vocabulary.')
        samples = sorted(name for name in names if name.startswith('version/1/samples/') and name.endswith('.profile.jsonld'))
        if not samples or 'version/1/samples/4013925.profile.jsonld' not in samples:
            raise ValueError('Portable is missing the reference set of profile serializations.')
    vocabulary_rep = rendition('portable-vocabulary', 'SKOS / SKOS-XL concept graphs in Portable',
                               'skos-jsonld', 'vocabulary.json', parts=[key])
    vocabulary_rep['description'] = (f'{len(paths)} JSON-LD files inside the Portable ZIP. Read the exact term id from '
        'vocabulary.json. Its UTF-8 SHA-256, in lowercase hex, forms the filename under version/1/vocabulary-graphs/, '
        'with the suffix .jsonld. The full ZIP checksum covers these members.')
    profiles = rendition('portable-sample-profiles', 'Sample profile graphs in Portable', 'sample-profile-jsonld', key)
    profiles['description'] = f'{len(samples)} example JSON-LD profiles in the Portable ZIP at version/1/samples/*.profile.jsonld, including version/1/samples/4013925.profile.jsonld.'
    return [vocabulary_rep, profiles]


def graph_plan(stage, invoice, pins, snapshot, shards):
    bundle = snapshot['componentBundle']['path']
    # The snapshot covers this ZIP and seven other, separately deposited files.
    parts = {k: v for k, v in snapshot['components'].items() if k not in EXTERNAL_SNAPSHOT_FILES}
    with ZipFile(stage / bundle) as archive:
        present = {info.filename for info in archive.infolist() if not info.is_dir()}
    if present != set(parts):
        raise ValueError('The deposited component ZIP and the edition snapshot list different members.')
    plan = {key: asset_options(key) for key in pins}
    for key, pin in pins.items():
        plan[key]['hashes'] = [{'hdm:algorithm': 'md5', 'hdm:value': pin['checksum'].removeprefix('md5:')}]
    for key in shards:
        plan[key]['roles'] = ['preservation', 'delivery']
    plan[bundle].update(inventory='complete', memberMetadata={key: asset_options(key) for key in parts})
    # Embedded ZIPs are files, never independent top-level transport archives.
    for opts in plan[bundle]['memberMetadata'].values():
        opts.pop('inventory', None)
    plan[INDEX].update(roles=['metadata', 'collection-index'], annotations={
        'conformsTo': ref(COLLECTION_PROFILE), 'about': [ref(physical_id(key)) for key in shards],
        'hdm:rightsStatement': ref('#rights-catalogue'), 'prov:wasDerivedFrom': ref(LOCATOR),
        'description': 'Exact original identifiers in the namespace ' + NAMESPACE})
    terms = {'components': 'The rights and credits attached to each dataset, work, media file and software component apply. Project-owned software is licensed under Apache-2.0. Other software and media retain their own terms.',
             'software': 'Apache License 2.0 covers the project-owned code. Third-party components retain the terms of their respective authors.',
             'portable': 'The project-owned reader is licensed under Apache-2.0. In version/1/assets/, the Ariston MIMUL 4059-1 images are resized derivatives of the 2023 DISKOS photograph by Forschungsstelle DIGITAL ORGANOLOGY, Musikinstrumentenmuseum der Universität Leipzig, under CC BY-SA 4.0. The Kinoorgel Opus samples also use CC BY-SA 4.0. The recording source is 10.5281/zenodo.22147176. Individual credits and exact archive paths are in version/1/kinoorgel-recordings.json. Catalogue and Navigator data have their own rights statements.',
             'catalogue': read_json(stage / 'dataset.json')['rights'],
             'concordance': 'The MODAVIS Pipe Organ Dataset 1.6.0 and the historical musiXplora Zenodo dictionary are credited separately in external-concordance.json. Follow the terms for each source and its third-party material.',
             'navigator': 'The Navigator supplement manifest and EDITION-1-NAVIGATOR.md identify the sources, versions and applicable terms. POD and the geographic authorities retain their separate attribution and reuse conditions.'}
    kino = EDITION_URL + '/en/id/4013925'
    entities = [{'@id': '#rights-' + key, '@type': ['CreativeWork', 'hdm:RightsStatement'], 'name': 'Rights: ' + key, 'description': value} for key, value in terms.items()]
    sources, credits = credit_sources(stage, invoice)
    for statement in entities:
        key = statement['@id'].removeprefix('#rights-')
        if key in credits:
            statement['isBasedOn'] = credits[key]
        if key == 'software':
            statement['license'] = ref('https://www.apache.org/licenses/LICENSE-2.0')
    entities.extend(sources)
    root_credits, people_and_source, subject_credits = hdm_credits()
    entities.extend(people_and_source)
    portable = next(k for k in pins if k.startswith('openMusiXplora-Portable-'))
    entities.extend(portable_renditions(stage, portable))
    entities += [{'@id': '#edition', '@type': 'CreativeWork', 'name': 'openMusiXplora Data Edition 1',
                   'identifier': EDITION, 'dct:issued': invoice['edition']['issued'],
                   'additionalProperty': ref('#source-data-cutoff'), 'isPartOf': ref('#edition-series'), **subject_credits},
                  {'@id': '#source-data-cutoff', '@type': 'PropertyValue', 'propertyID': 'source_data_cutoff',
                   'name': 'musiXplora source-data cutoff', 'value': invoice['source_data_cutoff'],
                   'description': 'Cutoff for the original Leipzig musiXplora data included in this edition.'},
                  {'@id': '#edition-series', '@type': ['CreativeWorkSeries', 'http://www.w3.org/ns/dcat#DatasetSeries'],
                   'name': 'openMusiXplora data editions', 'dct:accrualPeriodicity': ref(ANNUAL),
                   'description': 'Further editions are expected annually.'},
                  {'@id': ANNUAL, '@type': 'DefinedTerm', 'name': 'Annual', 'termCode': 'ANNUAL'},
                  {'@id': '#kinoorgel', '@type': 'Thing', 'name': 'Kinoorgel', 'identifier': '4013925', 'url': ref(kino)},
                  {'@id': kino, '@type': 'WebPage', 'name': 'Kinoorgel, Data Edition 1'},
                  {'@id': COLLECTION_PROFILE, '@type': ['CreativeWork', 'Profile'], 'name': 'HDM Collection Index 1.0.0'},
                  rendition('native-json', 'Native JSON records', 'indexed-collection', INDEX, parts=list(shards)),
                  rendition('relationships', 'Catalogue relationships, gzip-compressed RDF N-Triples', 'rdf-n-triples', 'relationships.nt.gz'),
                  rendition('navigator-annotations', 'Navigator reconciliation, gzip-compressed Web Annotation JSON-LD', 'web-annotation-jsonld', invoice['navigator_link_revision'] + '.jsonld.gz'),
                  rendition('database', 'Public catalogue, gzip-compressed SQLite', 'sqlite', 'catalogue.sqlite.gz'),
                  rendition('portable', 'openMusiXplora Portable with Navigator links', 'static-site', portable)]
    for key, (member, label, mime) in RDF_MEMBERS.items():
        plan[bundle]['memberMetadata'][member].update(mediaType=mime, roles=['derivative', 'delivery'])
        entities.append(rendition('kinoorgel-' + key, 'Kinoorgel: ' + label, key, member_id(bundle, member), subject='#kinoorgel'))
    return plan, {'root': {'identifier': 'https://doi.org/' + invoice['version_doi'],
                           'version': '1', 'dct:issued': invoice['edition']['issued'],
                           'additionalProperty': ref('#source-data-cutoff'), 'isPartOf': ref('#edition-series'),
                           'mainEntity': ref('#native-json'), **root_credits}, 'entities': entities}


def build(input_dir, reference, start_here, output, publication_date):
    if publication_date.isoformat() != PUBLICATION_DATE:
        raise ValueError(f'The official publication date of Data Edition 1 is {PUBLICATION_DATE}.')
    invoice = read_json(reference)
    pins = original_pins(invoice)
    allowed = pins.keys() | {INVENTORY, INDEX, DESCRIPTOR, START}
    unexpected = {path.name for path in input_dir.iterdir()} - allowed
    if unexpected:
        raise ValueError(f'Unexpected input files: {sorted(unexpected)}')
    if not output.parent.is_dir() or output.exists() or output.resolve().is_relative_to(input_dir.resolve()):
        raise ValueError('Use a new sibling output directory with an existing parent.')
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / 'deposit'
        stage.mkdir()
        for name, pin in pins.items():
            source = input_dir / name
            if source.is_symlink() or not source.is_file() or source.stat().st_size != pin['bytes']:
                raise ValueError(f'Missing or changed input: {name}')
            try:
                os.link(source, stage / name)
            except OSError:
                shutil.copyfile(source, stage / name)
        for name in (LOCATOR, 'edition-snapshot.json', 'native-manifest.json', 'dataset.json', 'external-concordance.json',
                     'edition.json', 'navigator-supplement-' + invoice['navigator_link_revision'] + '.json'):
            if inventory_entry(stage / name) != pins[name]:
                raise ValueError(f'Input checksum mismatch: {name}')
        registration = read_json(stage / 'edition.json')
        if registration != {'number': 1, 'id': EDITION, 'issued': PUBLICATION_DATE}:
            raise ValueError('The deposited edition registration disagrees with the official release date.')
        snapshot = read_json(stage / 'edition-snapshot.json')
        manifest = read_json(stage / 'native-manifest.json')
        shards = {row['name']: row['count'] for row in manifest['shards']}
        families = snapshot['recordLocations']['types']
        if (snapshot['edition']['id'] != EDITION or manifest['edition']['id'] != EDITION or
                manifest['records'] != sum(shards.values()) or sum(families.values()) != 221004 or
                set(shards) != {name for name in pins if re.fullmatch(r'records-\d{4}\.zip', name)}):
            raise ValueError('Edition snapshot and native shard manifest disagree.')
        write_index(stage / INDEX, collection_rows(stage / LOCATOR, shards, families), compressed=True)
        shutil.copyfile(start_here, stage / START)
        new_pins = [inventory_entry(stage / key) for key in (INDEX, START)]
        edition_inventory = revised_inventory(invoice, new_pins)
        (stage / INVENTORY).write_text(json.dumps(edition_inventory, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        pins.update({row['filename']: row for row in [*new_pins, inventory_entry(stage / INVENTORY)]})
        plan, metadata = graph_plan(stage, edition_inventory, pins, snapshot, shards)
        doc = build_package(stage, plan, name='openMusiXplora · Datenausgabe 1 / Data Edition 1',
                            description=('The Leipzig musiXplora data, native JSON, Linked Data distributions, Navigator reconciliation '
                                         'and the Portable reader. The official release date of Data Edition 1 is '
                                         f'{PUBLICATION_DATE}. The cutoff for the original musiXplora source data is '
                                         f'{SOURCE_DATA_CUTOFF}. Further data editions are expected annually.'),
                            date_published=publication_date.isoformat(), license_id='#rights-components', metadata=metadata)
        nodes = {n['@id']: n for n in doc['@graph']}
        # v1.0.2 uses the 1.0 context and validators but emits a stale human-readable profile name.
        nodes[PROFILE]['name'] = 'Heritage Deposit Manifest 1.0.0'
        for key, row in pins.items():
            node = nodes[physical_id(key)]
            if (node['contentSize'], node['sha256']) != (str(row['bytes']), row['sha256']):
                raise ValueError(f'Deposited payload differs from the trusted inventory: {key}')
        for key, row in snapshot['components'].items():
            if key == 'native/native-manifest.json':
                member = nodes['native-manifest.json']
            elif key in EXTERNAL_SNAPSHOT_FILES:
                member = nodes[physical_id(key)]
            else:
                member = nodes[member_id(snapshot['componentBundle']['path'], key)]
            if (member['contentSize'], member['sha256']) != (str(row['bytes']), row['sha256']):
                raise ValueError(f'ZIP member differs from the frozen snapshot: {key}')
        validate_shacl(doc)
        write_manifest(stage, doc)
        stage.rename(output)
    return {'directory': str(output), 'namespace': NAMESPACE, 'indexedRecords': sum(shards.values()),
            'carriers': len(shards), 'physicalFilesIncludingDescriptor': len(pins) + 1,
            'generated': [inventory_entry(output / key) for key in (INDEX, START, INVENTORY, DESCRIPTOR)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input_directory', type=Path, help='Flat, read-only deposit payloads')
    parser.add_argument('output_directory', type=Path, help='New directory beside input')
    parser.add_argument('--inventory', required=True, type=Path, help='Trusted Edition 1 inventory, revision 1 or 2')
    parser.add_argument('--start-here', required=True, type=Path, help='Approved, bilingual START-HERE.md')
    parser.add_argument('--publication-date', default=date.fromisoformat(PUBLICATION_DATE), type=date.fromisoformat,
                        help='Official publication date of Data Edition 1, YYYY-MM-DD')
    args = parser.parse_args()
    print(json.dumps(build(args.input_directory, args.inventory, args.start_here, args.output_directory, args.publication_date), indent=2))


if __name__ == '__main__':
    main()
