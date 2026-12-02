"""Canonical catalogue identifiers, shared by the API and the portable RDF exporter."""
from urllib.parse import quote

ORIGIN = 'https://musixplora.modavis.org'


def part(text):
    return quote(str(text), safe='')


def public_id(identifier):
    return ORIGIN + '/id/' + part(identifier)
