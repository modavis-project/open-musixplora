"""Verify a physically complete static catalogue against its independently supplied edition index digest."""
import argparse
import gzip
import json
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_record_files import MANIFEST, member_path, verify
from ontology_profile import record_graph
from scholarship import notes_for
from portable_records import digest as sha256_bytes
from release_stream import digest
from static_editions_reader import StaticEdition
from vocabulary_rdf import concept_graph, concept_graph_path, portable_vocabulary


def qualify_snapshot(directory, config, reader):
    from edition_artifacts import LOCATIONS, SNAPSHOT, site_fields
    from graph_distributions import graph_file
    from ops.prepare_zenodo import file_entry, snapshot_entries

    expected = site_fields(directory)
    if (expected['editionSnapshot'] != config.get('editionSnapshot') or
            expected['recordLocations'] != config.get('recordLocations')):
        raise ValueError('Static configuration differs from the edition snapshot')
    snapshot = json.loads((directory / SNAPSHOT).read_bytes())
    pinned = directory / expected['editionSnapshot']['immutablePath']
    if pinned.read_bytes() != (directory / SNAPSHOT).read_bytes():
        raise ValueError('Immutable and current snapshots differ')
    for path, component in snapshot['components'].items():
        if Path(path).is_absolute() or '..' in Path(path).parts:
            raise ValueError('Invalid component path')
        actual = file_entry(directory / path)
        if any(actual[k] != component[k] for k in ('sha256', 'bytes')):
            raise ValueError('Loose component differs from its recorded version: ' + path)
    archives = directory / 'native/native-manifest.json'
    index = directory / 'index.json'
    components = [file_entry(directory / name) for name in
                  ('relationships.nt.gz', 'vocabulary.json', 'external-concordance.csv.gz', 'place-snapshot.zip')]
    snapshot_entries(directory / SNAPSHOT, archives, index, components + [file_entry(archives), file_entry(index)])
    files = config.get('graphFiles', {})
    notes = json.loads((directory / 'editorial-annotations.json').read_bytes())['notes']
    for key, formats in expected['graphFiles'].items():
        if any(files.get(key, {}).get(k) != path for k, path in formats.items()):
            raise ValueError('Static graph links differ from the graph inventory')
    for key, formats in files.items():
        record = reader.get(key)
        relevant = [note for note in notes if key in (note['subject'], note['object'])]
        for kind, href in formats.items():
            if Path(href).is_absolute() or '..' in Path(href).parts:
                raise ValueError('Invalid graph path')
            raw = graph_file(kind, record['profile'], record['relationships'], reader.index['edition']['number'],
                             statements=record['statements'], identifiers=record['identifiers'], editorial_notes=relevant)
            if (directory / href).read_bytes() != raw:
                raise ValueError(f'Static graph file differs from the edition: {key} ({kind})')
    return {'edition_snapshot_sha256': digest(pinned), 'record_locations_sha256': digest(directory / LOCATIONS),
            'verified_typed_record_locations': snapshot['recordLocations']['rows'],
            'verified_component_files': len(snapshot['components']),
            'verified_graph_files': sum(map(len, files.values()))}


def qualify_vocabulary(directory, config, reader):
    declared = config.get('vocabularyGraphCount')
    if declared is None:
        return {}
    terms = portable_vocabulary(reader)
    search_terms = json.loads(gzip.decompress((directory / 'discovery/vocabulary.json.gz').read_bytes()))
    if (len(terms) != declared or len(search_terms) != declared
            or sorted(search_terms, key=lambda term: term['id']) != sorted(terms, key=lambda term: term['id'])):
        raise ValueError('Vocabulary graph and search terms differ from the edition')
    paths = set()
    for term in terms:
        path = directory / concept_graph_path(term['id'])
        if path in paths or json.loads(path.read_bytes()) != concept_graph(term, config['edition']['number']):
            raise ValueError('Vocabulary graph differs from the edition: ' + term['id'])
        paths.add(path)
    if paths != set((directory / 'vocabulary-graphs').iterdir()):
        raise ValueError('Vocabulary graph inventory differs from the edition')
    return {'verified_vocabulary_graphs': len(paths)}


def qualify(site, number, pin, scratch):
    version = site / 'version' / str(number)
    config = json.loads((version / 'site.json').read_bytes())
    discovery = json.loads((version / 'discovery/index.json').read_bytes())
    register = json.loads((site / 'editions.json').read_bytes())
    native_path = version / 'native' / MANIFEST
    native = json.loads(native_path.read_bytes())
    if not any(row['number'] == number and row['id'] == config['edition']['id'] for row in register['editions']):
        raise ValueError('Missing edition from the static register')
    with StaticEdition(version, pin) as reader:
        if (config['edition'] != reader.index['edition'] or native['edition'] != reader.index['edition']
                or config['indexSha256'] != pin or native['source_index_sha256'] != pin):
            raise ValueError('Edition identity mismatch')
        verified = {}
        for kind, blocks in reader.index['blocks'].items():
            count = 0
            for block in blocks:
                plain = reader.member(block)
                if plain.count(b'\n') != block['count'] or not plain.endswith(b'\n'):
                    raise ValueError('Incomplete verified block: ' + block['member'])
                count += block['count']
            if count != reader.index['counts'][kind] or count != config['counts'][kind]:
                raise ValueError('Incorrect projected total: ' + kind)
            verified[kind] = count
        for block in reader.index['metadata'].values():
            reader.member(block)
        if (discovery['total'] != verified['records'] or sum(discovery['counts'].values()) != verified['records']
                or config['counts']['concepts'] != discovery['vocabularyCount']):
            raise ValueError('Discovery index differs from the edition')
        vocabulary = qualify_vocabulary(version, config, reader)
        if sum(shard['count'] for shard in native['shards']) != verified['records']:
            raise ValueError('Native records total differs from the edition')
        if notes_hash := config.get('editorialNotesSha256'):
            notes = version / 'editorial-annotations.json'
            if digest(notes) != notes_hash or json.loads(notes.read_bytes())['edition'] != config['edition']['id']:
                raise ValueError('Editorial annotations differ from the edition inventory')
        if description_path := config.get('editionDescription'):
            description = json.loads((version / description_path).read_bytes())
            coverage = description['coverage']
            if (description['edition']['id'] != config['edition']['id']
                    or coverage['original_ids'] != verified['records']
                    or coverage['base_distinct_evidence_rows'] != verified['evidence']
                    or coverage['vocabulary_concepts'] != discovery['vocabularyCount']):
                raise ValueError('Edition description differs from the verified coverage')
        samples = {}
        for key, href in config['samples'].items():
            raw = reader.get_bytes(key)
            if (version / href).read_bytes() != raw:
                raise ValueError('Sample differs from the archived record: ' + key)
            if config['native']['mode'] == 'loose':
                path = version / config['native']['base'] / member_path(key)
                if path.read_bytes() != raw:
                    raise ValueError('Native link differs from archive: ' + key)
            if graph_path := config.get('graphSamples', {}).get(key):
                record = json.loads(raw)
                expected = record_graph(record['profile'], record['relationships'], number,
                    editorial_notes=notes_for(config['edition']['id'], key))
                if json.loads((version / graph_path).read_bytes()) != expected:
                    raise ValueError('JSON-LD sample differs from the edition: ' + key)
            samples[key] = {'bytes':len(raw), 'sha256':sha256_bytes(raw)}
        for link in config['downloads']:
            path = version/link['href']
            if path.stat().st_size != link['bytes'] or digest(path) != link['sha256']:
                raise ValueError('Broken download: ' + link['href'])
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            # Replay every named JSON member against the independently pinned index and
            # the byte-exact archive reconstructed from the ordinary static files.
            archive = reader.index['archive']
            reader.restore_zip(Path(tmp) / archive['name'])
            index_path = Path(tmp) / 'index.json'
            shutil.copyfile(version / 'index.json', index_path)
            if verify(native_path, index_path) != verified['records']:
                raise ValueError('Native download does not preserve every catalogue record')
        snapshot = qualify_snapshot(version, config, reader) if 'editionSnapshot' in config else {}
        return {'edition': config['edition']['id'], 'index_sha256':pin, **verified, **snapshot, **vocabulary,
                'concepts':discovery['vocabularyCount'],
                'verified_compressed_blocks':sum(map(len, reader.index['blocks'].values()))+len(reader.index['metadata']),
                'reconstructed_zip_sha256':reader.index['archive']['sha256'], 'verified_native_zips':len(native['shards']),
                'exact_native_records':verified['records'], 'verified_graph_samples':len(config.get('graphSamples', {})),
                'verified_downloads':len(config['downloads']), 'samples':samples}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('site',type=Path)
    p.add_argument('--edition',type=int,required=True)
    p.add_argument('--index-sha256',required=True)
    p.add_argument('--scratch',type=Path,help='Temporary storage for one reconstructed edition ZIP')
    a = p.parse_args()
    print(json.dumps(qualify(a.site,a.edition,a.index_sha256,a.scratch),ensure_ascii=False,indent=2))
