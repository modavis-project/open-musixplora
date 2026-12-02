"""Look up verified archive members for an edition without making network requests."""
from contextlib import closing
from functools import lru_cache
import sqlite3
from urllib.parse import quote

DATABASE = "zenodo-locations.sqlite"
SCHEMA_VERSION = 1
FORMATS = {"native-json": "application/json", "cidoc-crm": "text/turtle", "modon": "application/ld+json"}


@lru_cache(maxsize=1024)
def _lookup(path, file_identity, edition_id, record_id, doi, index_sha256, identifier):
    """The file identity invalidates cached lookups after an atomic installation."""
    uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return tuple(db.execute("""
            SELECT representation, archive, member, bytes, sha256 FROM members
            WHERE id=? AND EXISTS (
                SELECT 1 FROM binding WHERE schema_version=? AND edition=? AND record_id=?
                                      AND version_doi=? AND index_sha256=?
            ) ORDER BY CASE representation WHEN 'native-json' THEN 0 ELSE 1 END, representation
        """, (identifier, SCHEMA_VERSION, edition_id, record_id, doi, index_sha256)))


def attach(doc, edition):
    deposit = getattr(edition, "deposit", None)
    if not deposit:
        return
    path = edition.root / DATABASE
    try:
        info = path.stat()
        rows = _lookup(path, (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns),
                       edition.id, deposit["record_id"], deposit["version_doi"],
                       deposit["files"]["index"]["sha256"], doc["id"])
    except (OSError, sqlite3.Error):
        # The catalogue remains readable during loss or recovery of an optional local index.
        return
    if rows:
        base = deposit["record_url"] + "/files/"
        doc["archived_representations"] = [
            {"format": kind, "media_type": FORMATS[kind], "url": base + quote(archive, safe="")
             + "/container/" + quote(member, safe="/"), "bytes": size, "sha256": digest}
            for kind, archive, member, size, digest in rows
        ]
