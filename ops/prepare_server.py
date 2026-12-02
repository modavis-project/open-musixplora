"""Restore the numbered Edition 1 server from checksummed public distributions."""
import argparse
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import discovery
import editions
import navigator_links
from catalogue import opened
from ops.edition_download import check_public, fetch, inventory
from ops.publication import bind_zenodo, commit
from ops.stage import visualization_files


def load(path):
    return json.loads(path.read_bytes())


def restore_database(source, target, expected):
    digest = hashlib.sha256()
    count = 0
    with gzip.open(source, 'rb') as raw, target.open('xb') as output:
        for chunk in iter(lambda: raw.read(1 << 20), b''):
            count += len(chunk)
            if count > expected['bytes']:
                raise ValueError('Decoded catalogue exceeds the edition size')
            digest.update(chunk)
            output.write(chunk)
    if count != expected['bytes'] or digest.hexdigest() != expected['sha256']:
        raise ValueError('Decoded catalogue differs from Edition 1')
    with opened(target) as db:
        if dict(db.execute('SELECT key,value FROM meta')).get('privacy_masked_person_records') != '22':
            raise ValueError('Edition 1 privacy coverage differs')


def restore_links(source, dest, descriptor):
    with gzip.open(source, 'rb') as payload:
        raw = payload.read(128 << 20)
        if payload.read(1):
            raise ValueError('Navigator distribution exceeds the release bound')
    if hashlib.sha256(raw).hexdigest() != descriptor['native_sha256']:
        raise ValueError('Navigator distribution failed its decoded checksum')
    info = navigator_links.save(json.loads(raw), dest)
    if info['version'] != descriptor['version'] or info['sha256'] != descriptor['native_sha256']:
        raise ValueError('Navigator revision differs from the frozen edition')
    navigator_links.read(dest, navigator_links.EDITION)


def build_indexes(release, output, edition):
    print('Building search and research indexes from the verified catalogue', flush=True)
    discovery.build(release)
    with closing(sqlite3.connect((release / 'discovery.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('pragma quick_check').fetchone()[0] != 'ok':
            raise ValueError('Invalid discovery index')
    directory = output / edition
    records = discovery.build_presence(release, edition, directory)
    for module, destination in (('graph_topology.py', directory), ('structured_search.py', directory),
                                ('event_cohorts.py', directory), ('sound_sampling.py', output)):
        subprocess.run([sys.executable, str(ROOT / module), str(release / 'catalogue.sqlite'),
                        str(destination), '--edition', edition], check=True)
    files = visualization_files(output, edition, load(release / 'downloads/manifest.json')['release'], records)
    if len(files) != 8:  # Three descriptor/payload pairs, field-presence flags and sound coverage.
        raise ValueError('Incomplete edition research indexes')


def prepare(destination, source=None, reserve_gib=8, *, bind=False):
    destination = destination.absolute()
    destination.parent.mkdir(exist_ok=True, parents=True)
    lock = destination.with_name('.' + destination.name + '.prepare.lock')
    with lock.open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f'A preparation is already running for {destination}') from exc
        return _assemble(destination, source, reserve_gib, bind)


def _assemble(destination, source, reserve_gib, bind):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f'Choose a new server data directory: {destination}')
    if bind:
        try:
            check_public()
        except ValueError as exc:
            raise ValueError('Public Zenodo verification failed. Omit --bind-zenodo for an offline rehearsal. '
                             + str(exc)) from exc
    rows = inventory()
    binding = load(ROOT / 'edition/1/server.json')
    edition = binding['register']['current']
    release_inventory = load(ROOT / 'edition/1/files.json')
    revision = release_inventory['navigator_link_revision']
    if edition != release_inventory['edition']['id'] or edition != navigator_links.EDITION:
        raise ValueError('Server and release inventories disagree on the edition')
    if reserve_gib < 0:
        raise ValueError('Storage reserve must be non-negative')
    with tempfile.TemporaryDirectory(prefix='.openmxp-prepare-', dir=destination.parent) as temp:
        tree = Path(temp) / 'data'
        archive = tree / 'editions'
        release = archive / edition
        downloads = release / 'downloads'
        downloads.mkdir(parents=True)
        base = load(fetch('manifest.json', downloads, source))
        files = [f['name'] for f in base['files']]
        if any(f['bytes'] != rows[f['name']]['bytes'] or f['sha256'] != rows[f['name']]['sha256'] for f in base['files']):
            raise ValueError('Base distribution manifest disagrees with the record inventory')
        # Includes decompression, discovery/visual indexes, directory overhead and temporary SQLite work.
        needed = (sum(rows[n]['bytes'] for n in files) + binding['database']['bytes'] + (2 + reserve_gib) * 1024**3)
        if shutil.disk_usage(destination.parent).free < needed:
            raise OSError(f'Server preparation requires {needed / (1024**3):.1f} GiB free including the reserve')
        for name in ['SHA256SUMS', *files]:
            fetch(name, downloads, source)
        for name in ('place-snapshot-manifest.json', 'place-snapshot.json', 'place-snapshot.zip'):
            fetch(name, release / 'public-data', source)
        for name in ('edition.json', 'vocabulary-data.json'):
            fetch(name, release, source)
        restored_edition = editions.Edition.read(release)
        if restored_edition.id != edition or load(release / 'edition.json') != release_inventory['edition']:
            raise ValueError('Recovered files disagree with the registered edition')
        restore_database(downloads / 'catalogue.sqlite.gz', release / 'catalogue.sqlite', binding['database'])
        if load(downloads / 'dataset.json')['coverage']['privacy_masked_person_records'] != 22:
            raise ValueError('Recovered dataset lacks Edition 1 masking information')
        supplement = tree / 'supplement-downloads'
        descriptor = load(fetch(f'navigator-supplement-{revision}.json', supplement, source))
        if (descriptor['version'] != revision or descriptor['edition']['id'] != edition
                or descriptor['native_sha256'] != navigator_links.RELEASE_SHA256):
            raise ValueError('Navigator supplement does not identify this edition')
        restore_links(fetch(revision + '.json.gz', supplement, source), tree / 'navigator-links' / edition, descriptor)
        build_indexes(release, tree / 'visualization-data', edition)
        commit(archive, binding['register'])
        if bind:
            record_id = str(release_inventory['record_id'])
            bind_zenodo(archive, edition, record_id, release_inventory['version_doi'], rows['index.json']['sha256'])
            subprocess.run([sys.executable, str(ROOT / 'ops/bind_server_members.py'), str(release)], check=True)
        # Containers run as UID 10001, including when the build operator used a private umask.
        for path in tree.rglob('*'):
            path.chmod(0o755 if path.is_dir() else 0o644)
        tree.chmod(0o755)
        # POSIX rename refuses to replace a nonempty directory, including a concurrent winner.
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        tree.rename(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, help='New directory for the ready-to-mount server data')
    parser.add_argument('--from-dir', type=Path, help='Read verified files from a flat local copy of the deposit')
    parser.add_argument('--reserve-gib', type=int, default=8, help='Free space to keep after preparation (default 8 GiB)')
    parser.add_argument('--bind-zenodo', action='store_true',
                        help='After publication, verify anonymous record and member access and enable archive links')
    args = parser.parse_args()
    try:
        print(prepare(args.destination, args.from_dir, args.reserve_gib, bind=args.bind_zenodo))
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
