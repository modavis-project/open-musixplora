"""Convert a record or a complete openMusiXplora Portable edition to the public JSON-LD profile."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from ontology_profile import record_graph
from static_editions_reader import StaticEdition


def export(directory, identifier, pinned=None):
    root = Path(directory)
    site = json.loads((root / 'site.json').read_bytes())
    notes_bytes = (root / 'editorial-annotations.json').read_bytes()
    if hashlib.sha256(notes_bytes).hexdigest() != site['editorialNotesSha256']:
        raise ValueError('Editorial annotations fail the inventory checksum')
    annotations = json.loads(notes_bytes)
    with StaticEdition(root, pinned or site['indexSha256']) as reader:
        edition = reader.index['edition']
        if site['edition'] != edition or annotations['edition'] != edition['id']:
            raise ValueError('Editorial annotations or metadata belong to another edition')
        by_record = {}
        for note in annotations['notes']:
            for key in {note['subject'], note['object']}:
                by_record.setdefault(key, []).append(note)
        if identifier is None:
            records = (json.loads(line) for block in reader.index['blocks']['records']
                       for line in reader.member(block).splitlines())
        else:
            records = (reader.get(identifier),)
        for record in records:
            profile = record['profile']
            yield record_graph(profile, record['relationships'], edition['number'],
                               editorial_notes=by_record.get(profile['id'], ()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('edition_directory', type=Path)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--id', help='Exact original ID of a single record')
    choice.add_argument('--all', action='store_true', help='Stream all records as JSON Lines')
    parser.add_argument('--index-sha256', help='Pin the index to an independently obtained checksum')
    args = parser.parse_args()
    try:
        for graph in export(args.edition_directory, args.id, args.index_sha256):
            print(json.dumps(graph, ensure_ascii=False, separators=(',', ':')))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, str(exc) + '\n')
