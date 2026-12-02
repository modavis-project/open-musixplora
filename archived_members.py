"""Look up verified archive members for an edition without making network requests."""
from contextlib import closing
from functools import lru_cache
import hashlib
import sqlite3
from urllib.parse import quote

from graph_distributions import file_url

DATABASE = "zenodo-locations.sqlite"
SCHEMA_VERSION = 1
FORMATS = {"native-json": "application/json", "cidoc-crm": "text/turtle", "modon": "application/ld+json"}


def database(path):
    uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    return closing(sqlite3.connect(uri, uri=True))


@lru_cache(maxsize=1024)
def _lookup(path, file_identity, edition_id, record_id, doi, index_sha256, identifier):
    """The file identity invalidates cached lookups after an atomic installation."""
    with database(path) as db:
        if not db.execute("SELECT 1 FROM binding WHERE schema_version=? AND edition=? AND record_id=? "
                          "AND version_doi=? AND index_sha256=?",
                          (SCHEMA_VERSION, edition_id, record_id, doi, index_sha256)).fetchone():
            return ()
        columns = "representation, archive, member, bytes, sha256"
        query = f"SELECT {columns}, 0 AS local FROM members WHERE id=?1"
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='graph_copies'").fetchone():
            query += f" UNION ALL SELECT {columns}, 1 AS local FROM graph_copies WHERE id=?1"
        return tuple(db.execute("SELECT * FROM (" + query + ") ORDER BY representation!='native-json', representation",
                                (identifier,)))


def graph_copy(edition, identifier, kind, digest):
    """Read the exact bytes installed with the edition, checking the selected representation."""
    with database(edition.root / DATABASE) as db:
        row = db.execute("SELECT content FROM graph_copies WHERE id=? AND representation=? AND sha256=?",
                         (identifier, kind, digest)).fetchone()
    if not row or hashlib.sha256(row[0]).hexdigest() != digest:
        raise ValueError("Archived RDF copy failed its checksum")
    return row[0]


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
        return
    representations = []
    for kind, archive, member, size, digest, local in rows:
        archive_name = quote(archive, safe="")
        archive_url = f"https://zenodo.org/api/records/{deposit['record_id']}/files/{archive_name}/content"
        url = (file_url(kind, doc["id"], edition.number) if local else
               deposit["record_url"] + "/files/" + archive_name + "/container/" + quote(member, safe="/"))
        representations.append({"format": kind, "media_type": FORMATS[kind], "url": url, "bytes": size,
                                "sha256": digest, "delivery": "edition-copy" if local else "zenodo-member",
                                "archive_url": archive_url, "member_path": member})
    if representations:
        doc["archived_representations"] = representations
