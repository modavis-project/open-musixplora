"""Catalogue provenance and the separately dated, edition-specific editorial commentary."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

EDITION = 'ed-114971aee6cc1f41bba3'
NOTE_KEY = '2026-11-22-hupfeld-9020'
SCAN, ROLL, INVENTORY = '5429020', '4039020', '5020359'
REFERENCES = (
    ('00e909f6e4b010e0fdee2f0f-164010', 'Shelfmark of the scan', 'Sigel des Scaneintrags'),
    ('00e909f6e4b010e0fdee2f0f-164013', 'Catalogue title of the scan', 'Titel des Scaneintrags'),
    ('d80b9317f24bf9aa08f50d60-138766', 'Link from the scan to the inventory record', 'Verweis vom Scan auf den Inventareintrag'),
    ('d80b9317f24bf9aa08f50d60-78521', 'Link from the inventory record to the roll', 'Verweis vom Inventareintrag auf die Notenrolle'),
)


# Each issued note keeps its edition, dated key and exact JSON bytes.
# Give a subsequent interpretation a new dated key and preserve this binding.
ANNOTATION_FILES = Path(__file__).with_name('web') / 'annotation-versions'
ANNOTATION_REGISTER = {EDITION: {NOTE_KEY: '1b0d24f07ea8db8f3b24e2332fd33953e3ea4ae99e0479d02d822bc5ead0552d'}}
ANNOTATION_REGISTER['ed-3d4263b7e07af35d2133'] = {NOTE_KEY: '8d7a03f2cd878e5455190139f5ed1e348ace179a6ed3c26d80f002d1034e54fd'}


@lru_cache(maxsize=256)
def _read_annotation(folder, digest):
    raw = (folder / (digest + '.json')).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Annotation file differs from its registered SHA-256")
    return raw


def annotation_bytes(edition_id, digest):
    if digest not in ANNOTATION_REGISTER.get(edition_id, {}).values():
        raise KeyError(digest)
    return _read_annotation(ANNOTATION_FILES, digest)


def annotation(edition_id, key):
    digest = ANNOTATION_REGISTER[edition_id][key]
    note = json.loads(annotation_bytes(edition_id, digest))
    if note['source_fingerprint'] != edition_id or note['id'].rsplit('/', 1)[-1] != key:
        raise ValueError("Annotation identity differs from its edition binding")
    return note


def frozen_path(note):
    digest = ANNOTATION_REGISTER[note['source_fingerprint']][note['id'].rsplit('/', 1)[-1]]
    return 'annotation-versions/' + digest + '.json'


def edition_notes(edition_id):
    return [annotation(edition_id, key) for key in ANNOTATION_REGISTER.get(edition_id, {})]


@lru_cache(maxsize=128)
def _note_subjects(edition_id):
    return {note['id'].rsplit('/', 1)[-1]: (note['subject'], note['object']) for note in edition_notes(edition_id)}


def notes_for(edition_id, identifier):
    return [annotation(edition_id, key) for key, subjects in _note_subjects(edition_id).items() if identifier in subjects]


def assertion_basis(row):
    """Read the documented origins of an assertion without inferring its historical truth."""
    sources = set()
    for href in row.get('evidence', ()):
        if not isinstance(href, str):
            continue
        path = urlsplit(href).path
        if '/api/v1/evidence/editorial-' in path:
            sources.add('editorial_contribution')
        elif '/api/v1/evidence/' in path:
            sources.add('leipzig_catalogue_export')
        elif '/api/v1/place-snapshot/places/' in path:
            sources.add('leipzig_place_retrieval')
    if not sources:
        return {'origin': 'undetermined'}
    if len(sources) == 1:
        return {'origin': sources.pop()}
    return {'origin': 'multiple', 'sources': sorted(sources)}


def annotation_html(lang, notes, *, record_url=None, evidence_url=None, json_url=None, frozen_url=None):
    from views import display_date, esc, link, tr
    if not notes:
        return ''
    t = lambda en, de: tr(lang,en,de)
    record_url = record_url or (lambda key: '/' + lang + '/id/' + key)
    evidence_url = evidence_url or (lambda key: '/' + lang + '/evidence/' + key)
    json_url = json_url or (lambda note: note['id'])
    frozen_url = frozen_url or (lambda note: '/version/' + str(note['source_edition']) + '/api/v1/' + frozen_path(note))
    out = ['<aside class="editorial-reading"><h2>' + t('Editorial interpretation', 'Redaktionelle Einordnung') + '</h2>']
    for note in notes:
        out.append('<p>' + esc(note['labels'][lang]) + '</p>')
        labels = {SCAN:t('Reverse scan','Scan der Rückseite'), INVENTORY:t('Inventory record','Inventareintrag'), ROLL:t('Piano roll','Notenrolle')}
        related = []
        for key in ('subject', 'via', 'object'):
            identifier = note.get(key)
            if identifier:
                related.append(link(record_url(identifier), labels.get(identifier, t('Record', 'Eintrag')) + ' · ' + identifier))
        out.append('<p>' + ' · '.join(related) + '</p>')
        out.append('<details><summary>' + t('Evidence for this interpretation', 'Belege für die Einordnung') + '</summary><ul>')
        references = {key: t(en, de) for key, en, de in REFERENCES}
        for uri in note['evidence']:
            key = uri.rsplit('/', 1)[-1]
            out.append('<li>' + link(evidence_url(key), references.get(key, key)) + '</li>')
        out.append('</ul></details><p class="meta">' + esc(note['attribution_label']) + ' · ' + esc(display_date(lang, note['issued'])) +
                   ' · ' + link(json_url(note), 'JSON') + ' · ' + link(frozen_url(note), t('Citable file (SHA-256)', 'Zitierfähige Datei (SHA-256)')) + '</p>')
    return ''.join(out) + '</aside>'
