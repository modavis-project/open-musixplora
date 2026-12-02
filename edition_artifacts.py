"""Create a verified per-record locator and an edition-scoped component inventory."""
import argparse
from collections import Counter
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import re
import tempfile
import zipfile

from build_record_files import FORMAT, member_path, source_profiles
from release_stream import digest
from static_editions_reader import StaticEdition


LOCATIONS = 'record-locations.jsonl.gz'
SCHEMA = 'record-location.schema.json'
SNAPSHOT = 'edition-snapshot.json'
ROW_SCHEMA = {
    '$schema': 'https://json-schema.org/draft/2020-12/schema',
    'title': 'openMusiXplora record location, version 1',
    'type': 'object', 'additionalProperties': False,
    'required': ['id', 'type', 'archive', 'member', 'bytes', 'sha256'],
    'properties': {
        'id': {'type': 'string', 'minLength': 1, 'description': 'Exact original ID; case and whitespace are significant.'},
        'type': {'type': 'string', 'minLength': 1, 'description': 'Catalogue family as given by profile.type.'},
        'archive': {'type': 'string', 'pattern': '^records-[0-9]{4}\\.zip$', 'description': 'ZIP filename in native/ or a future deposit.'},
        'member': {'type': 'string', 'description': 'Literal member name in that ZIP. Encode once when used in a URL.'},
        'bytes': {'type': 'integer', 'minimum': 1},
        'sha256': {'type': 'string', 'pattern': '^[0-9a-f]{64}$', 'description': 'SHA-256 of exact uncompressed member bytes, including final newline.'},
    },
}


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def write_locations(source, dest, pin):
    native = json.loads((source / 'native/native-manifest.json').read_bytes())
    counts = Counter()
    with StaticEdition(source, index_sha256=pin) as reader:
        if (native['format'] != FORMAT or native['source_index_sha256'] != pin or
                native['edition'] != reader.index['edition']):
            raise ValueError('Incorrect native manifest or source edition')
        rows = iter(source_profiles(reader))
        with (dest / LOCATIONS).open('xb') as stream, gzip.GzipFile(
                fileobj=stream, mode='wb', mtime=0, filename='', compresslevel=5) as out:
            for i, shard in enumerate(native['shards'], 1):
                name = f'records-{i:04d}.zip'
                archive = source / 'native' / name
                if (name != shard['name'] or archive.stat().st_size != shard['bytes'] or
                        digest(archive) != shard['sha256']):
                    raise ValueError(f'Native archive verification failed: {name}')
                with zipfile.ZipFile(archive) as zip_file:
                    members = zip_file.infolist()
                    if not members or len(members) != shard['count']:
                        raise ValueError(f'Incorrect number of members in {name}')
                    for n, member in enumerate(members):
                        item = next(rows, None)
                        if item is None:
                            raise ValueError('Native archives contain extra records')
                        profile, raw = item
                        identifier = profile['id']
                        if ((n == 0 and identifier != shard['first']) or
                                (n == len(members)-1 and identifier != shard['last']) or
                                member.filename != member_path(identifier) or
                                member.file_size != len(raw) or zip_file.read(member) != raw):
                            raise ValueError(f'Archive member differs from the preserved record: {identifier!r}')
                        kind = profile['type']
                        if not isinstance(kind, str) or not kind:
                            raise ValueError(f'Missing catalogue family: {identifier!r}')
                        counts[kind] += 1
                        row = {'id': identifier, 'type': kind, 'archive': name,
                               'member': member.filename, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                        out.write((json.dumps(row, ensure_ascii=False, separators=(',', ':'))+'\n').encode())
        if next(rows, None) is not None or sum(counts.values()) != native['records'] or native['records'] != reader.index['counts']['records']:
            raise ValueError('Incomplete edition record locator')
    (dest / SCHEMA).write_bytes(json_bytes(ROW_SCHEMA))
    return {'rows': native['records'], 'types': dict(sorted(counts.items())), 'archiveDirectory': 'native/',
            'format': 'application/x-ndjson', 'compression': 'gzip', 'path': LOCATIONS, 'schema': SCHEMA,
            'sha256': digest(dest / LOCATIONS)}


def file_reference(path, name):
    return {'path': name, 'bytes': path.stat().st_size, 'sha256': digest(path)}


def immutable_file(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError(f'Immutable file already exists with different content: {path}')
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def graph_components(source, dest, index, notes):
    from graph_distributions import CRM_SPECIFICATION, EXTENSIONS, MEDIA_TYPES, PREFIXES, graph_file
    from ontology_profile import PROFILE

    root = Path(__file__).resolve().parent
    exporter = 'graph-export.pyz'
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        path = Path(tmp) / exporter
        with zipfile.ZipFile(path, 'x') as archive:
            for name in ('graph_distributions.py', 'ontology_profile.py', 'public_identifiers.py',
                         'static_editions_reader.py', 'portable_records.py'):
                entry = zipfile.ZipInfo('__main__.py' if name == 'graph_distributions.py' else name,
                                        (1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, (root / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
        immutable_file(dest / exporter, path.read_bytes())
    manifest = {'profiles': {
        'modon': {'specification': PROFILE, 'mediaType': MEDIA_TYPES['modon'],
                  'extension': EXTENSIONS['modon'], 'context': 'contexts/modon-omaro.jsonld'},
        'cidoc-crm': {'specification': CRM_SPECIFICATION, 'mediaType': MEDIA_TYPES['cidoc-crm'],
                      'extension': EXTENSIONS['cidoc-crm'], 'prefixes': PREFIXES}},
        'exporter': exporter, 'examples': {}}
    names = [exporter, 'graph-profiles.json']
    number = index['edition']['number']
    with StaticEdition(source, index_sha256=digest(source / 'index.json')) as reader:
        try:
            record = reader.get('4013925')
        except KeyError:
            record = None
    if record:
        manifest['examples']['4013925'] = {}
        relevant_notes = [n for n in notes['notes'] if '4013925' in (n['subject'], n['object'])]
        for kind, extension in EXTENSIONS.items():
            name = f'data/{kind}/4013925.{extension}'
            raw = graph_file(kind, record['profile'], record['relationships'], number,
                             editorial_notes=relevant_notes, statements=record['statements'],
                             identifiers=record['identifiers'])
            immutable_file(dest / name, raw)
            names.append(name)
            manifest['examples']['4013925'][kind] = file_reference(dest / name, name)
    immutable_file(dest / 'graph-profiles.json', json_bytes(manifest))
    return names


def snapshot(source, dest, pin, locator):
    """Freeze component bytes alongside the independently verified record locator."""
    import graph
    import ontology_profile

    index = json.loads((source / 'index.json').read_bytes())
    edition = index['edition']
    if digest(source / 'index.json') != pin:
        raise ValueError('Edition index differs from its trusted fingerprint')
    if (locator['rows'] != index['counts']['records'] or
            locator['sha256'] != digest(dest / LOCATIONS)):
        raise ValueError('The locator does not match the edition')
    generated = {
        'contexts/catalogue.jsonld': {'@context': graph.CONTEXT},
        'contexts/modon-omaro.jsonld': {'@context': ontology_profile.CONTEXT},
    }
    for name, value in generated.items():
        immutable_file(dest / name, json_bytes(value))
    # The bundle is also suitable for repositories that support only flat files.
    names = ['edition-description.json', 'editorial-annotations.json', 'ontology-profile.json',
             'ontology-export.pyz', SCHEMA, *generated]
    notes = json.loads((source / 'editorial-annotations.json').read_bytes())
    if notes['edition'] != edition['id']:
        raise ValueError('Editorial inventory refers to a different data edition')
    annotations = []
    ids = set()
    for note in notes['notes']:
        identifier = note['id']
        slug = identifier.rsplit('/', 1)[-1]
        if (identifier in ids or not re.fullmatch(r'[a-z0-9-]+', slug) or
                note['source_edition'] != edition['number'] or note['source_fingerprint'] != edition['id']):
            raise ValueError('Invalid or duplicate editorial annotation')
        ids.add(identifier)
        issued = date.fromisoformat(note['issued']).isoformat()
        original = f'annotations/{slug}.json'
        raw = (source / original).read_bytes()
        if json.loads(raw) != note:
            raise ValueError(f'Editorial inventory and annotation file disagree: {slug}')
        frozen = f'annotation-versions/{hashlib.sha256(raw).hexdigest()}.json'
        immutable_file(dest / frozen, raw)
        names.append(frozen)
        annotations.append({'id': identifier, 'issued': issued, 'sourceEditionIssued': edition['issued'],
                            **file_reference(dest / frozen, frozen)})
    names.extend(graph_components(source, dest, index, notes))
    def component(name):
        return dest / name if (dest / name).is_file() else source / name

    references = {name: file_reference(component(name), name) for name in names}
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        bundle = Path(tmp) / 'supplement.zip'
        with zipfile.ZipFile(bundle, 'x') as archive:
            for name in sorted(names):
                entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, component(name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                                 compresslevel=6)
        bundle_name = f'edition-components-{digest(bundle)}.zip'
        immutable_file(dest / bundle_name, bundle.read_bytes())
    for name in ('index.json', 'native/native-manifest.json', 'vocabulary.json',
                 'external-concordance.csv.gz', 'relationships.nt.gz', 'place-snapshot.zip', LOCATIONS):
        references[name] = file_reference(component(name), name)
    value = {'format': 'openMusiXplora-edition-snapshot/1', 'edition': edition,
             'latestAnnotationIssued': max((note['issued'] for note in annotations), default=None),
             'annotations': annotations, 'components': references, 'recordLocations': locator,
             'componentBundle': file_reference(dest / bundle_name, bundle_name)}
    raw = json_bytes(value)
    sha = hashlib.sha256(raw).hexdigest()
    immutable_file(dest / f'edition-snapshots/{sha}.json', raw)
    immutable_file(dest / SNAPSHOT, raw)
    return {'path': SNAPSHOT, 'sha256': sha, 'immutablePath': f'edition-snapshots/{sha}.json'}


def retain_history(previous, dest):
    """Copy independently addressable revisions when rebuilding the same numbered edition."""
    current = json.loads((dest / SNAPSHOT).read_bytes())
    old = json.loads((previous / SNAPSHOT).read_bytes())
    if old['edition'] != current['edition']:
        raise ValueError('Previous snapshots must belong to the same numbered edition')
    previous_raw = (previous / SNAPSHOT).read_bytes()
    required = previous / 'edition-snapshots' / (hashlib.sha256(previous_raw).hexdigest() + '.json')
    if not required.is_file() or required.read_bytes() != previous_raw:
        raise ValueError('Previous revision is missing its immutable snapshot')
    for path in sorted((previous / 'edition-snapshots').glob('*.json')):
        raw = path.read_bytes()
        value = json.loads(raw)
        if (path.stem != hashlib.sha256(raw).hexdigest() or value['edition'] != current['edition'] or
                value['format'] != current['format']):
            raise ValueError('Invalid immutable edition snapshot')
        for key in ('index.json', 'native/native-manifest.json', LOCATIONS, 'relationships.nt.gz',
                    'vocabulary.json', 'external-concordance.csv.gz', 'place-snapshot.zip'):
            if value['components'][key] != current['components'][key]:
                raise ValueError(f'The recorded data component changed within the same edition: {key}')
        bundle = value['componentBundle']
        if bundle['path'] != f"edition-components-{bundle['sha256']}.zip" or not re.fullmatch('[a-f0-9]{64}', bundle['sha256']):
            raise ValueError('Invalid immutable component bundle path')
        for item in [bundle, *value['annotations']]:
            if item is not bundle and item['path'] != f"annotation-versions/{item['sha256']}.json":
                raise ValueError('Invalid immutable editorial path')
            if not re.fullmatch('[a-f0-9]{64}', item['sha256']):
                raise ValueError('Invalid component digest')
            source = previous / item['path']
            if source.stat().st_size != item['bytes'] or digest(source) != item['sha256']:
                raise ValueError('Previously cited component has changed')
            immutable_file(dest / item['path'], source.read_bytes())
        immutable_file(dest / 'edition-snapshots' / path.name, raw)


def site_fields(directory):
    raw = (directory / SNAPSHOT).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    frozen = json.loads(raw)
    inventory = json.loads((directory / 'graph-profiles.json').read_bytes())
    return {'editionSnapshot': {'path': SNAPSHOT, 'sha256': sha, 'immutablePath': f'edition-snapshots/{sha}.json'},
            'recordLocations': frozen['recordLocations'],
            'graphFiles': {key: {kind: entry['path'] for kind, entry in formats.items()}
                           for key, formats in inventory['examples'].items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Self-contained static edition folder')
    parser.add_argument('output', type=Path, help='New directory for supplementary artifacts')
    parser.add_argument('--index-sha256', required=True)
    parser.add_argument('--previous-edition-directory', type=Path, help='Retain the previous editorial snapshots of this edition')
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        dest = Path(tmp) / 'artifacts'
        dest.mkdir()
        locator = write_locations(args.source, dest, args.index_sha256)
        print(json.dumps(locator), flush=True)
        snapshot(args.source, dest, args.index_sha256, locator)
        if args.previous_edition_directory:
            retain_history(args.previous_edition_directory, dest)
        dest.rename(args.output)


if __name__ == '__main__':
    main()
