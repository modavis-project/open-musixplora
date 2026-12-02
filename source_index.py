#!/usr/bin/env python3
"""Read the retained musiXplora tables through a disposable byte-offset index.

The index contains row locations, exact native references and browse labels.
Original JSON bytes stay in their preserved directory. Restricted administrative
tables contribute to the inventory but never return payloads through this API.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any, Callable, Iterator


DEFAULT_SOURCE = Path("musiXplora-Data")
INDEX_VERSION = 2
MAX_INDEX_BYTES = 500 * 1024 * 1024
MIN_FREE_BYTES = 1024 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024
REFERENCE_FIELDS = frozenset(
    {
        "F41",
        "F41X",
        "F41Y",
        "maior",
        "minor",
        "sonus_id",
        "mxp_id",
        "MUSICI",
        "BACCAE",
        "LOCI",
        "CASAE",
        "CATALOGUS",
        "EVENTA",
        "SONUS",
        "RES",
        "MUSICI_ID",
        "BACCAE_ID",
        "LOCI_ID",
        "CASAE_ID",
        "CATALOGUS_ID",
        "EVENTA_ID",
        "SONUS_ID",
        "RES_ID",
    }
)
MASTER_FAMILIES = {
    "person": "musici",
    "loci_master": "loci",
    "casae_master": "casae",
    "baccae_master": "baccae",
    "res_master": "res",
    "catalogus_master": "catalogus",
    "ereignis": "eventa",
    "sonus_master": "sonus",
}
LABEL_FIELDS = {
    "name": ("musici", "surname", "F11", "F11A"),
    "vorname": ("musici", "forename", "F12", "F12A"),
    "loci_name": ("loci", "title", "F32", "F32A"),
    "casae_name": ("casae", "title", "F11", "F11A"),
    "baccae_titel": ("baccae", "title", "F21", "F21A"),
    "res_titel": ("res", "title", "F21", "F21A"),
    "catalogus_titel": ("catalogus", "title", "Titel", "NC"),
    "eventa_definition": ("eventa", "title", "Beschreibung", "NC"),
}
RESTRICTED_TABLES = frozenset(
    {
        "EditorKonfiguration",
        "TASTEN_Log",
        "TASTEN_Log_Nutzer",
        "TASTEN_Nutzer",
        "bearbeiter",
        "nutzer",
        "personTest",
        "test_person",
        "test_bilder",
        "url_shortener",
        "karteireiter",
        "module",
        "bilderVerwaltung",
    }
)
VOCABULARY_TABLES = (
    "synbeziehung",
    "target",
    "verbund",
    "synname",
    "synvorname",
    "synort",
    "synsparte",
    "synberufswd",
    "synberufnmu",
    "synkonfession",
    "syngeschlecht",
    "synproperties",
    "synsprache",
    "loci_synbezeichnung",
)


class ArchiveError(ValueError):
    """The input, index or request cannot be read under this archive contract."""


class RestrictedTableError(PermissionError):
    """Administrative or test payloads are outside the local web reader."""


def table_name(filename: str) -> str:
    return Path(filename).stem.removeprefix("mim_table_")


def visibility(name: str) -> str:
    if name == "geteilteDaten":
        return "projected"
    return (
        "restricted" if name.startswith("log_") or name in RESTRICTED_TABLES else "raw"
    )


def infer_family(identifier: str) -> str:
    if identifier and identifier[0].isalpha():
        return "musici"
    return {
        "1": "loci",
        "2": "res",
        "3": "casae",
        "4": "baccae",
        "5": "catalogus",
        "6": "eventa",
        "7": "sonus",
    }.get(identifier[:1], "unknown")


class JSONCursor:
    """Decode one value at a time while retaining absolute UTF-8 byte offsets."""

    def __init__(self, path: Path):
        self.stream = path.open("rb")
        self.buffer = ""
        self.position = 0
        self.byte_position = 0
        self.eof = False
        self.decoder = json.JSONDecoder()
        self.hash = hashlib.sha256()
        import codecs

        self.utf8 = codecs.getincrementaldecoder("utf-8")("strict")

    def close(self) -> None:
        self.stream.close()

    def _fill(self) -> bool:
        raw = self.stream.read(CHUNK_BYTES)
        self.hash.update(raw)
        self.eof = not raw
        self.buffer += self.utf8.decode(raw, final=self.eof)
        return bool(raw)

    def _compact(self) -> None:
        if self.position >= CHUNK_BYTES:
            self.buffer = self.buffer[self.position :]
            self.position = 0

    def skip_space(self) -> None:
        while True:
            while (
                self.position < len(self.buffer)
                and self.buffer[self.position] in " \t\r\n\ufeff"
            ):
                self.byte_position += len(self.buffer[self.position].encode("utf-8"))
                self.position += 1
            if self.position < len(self.buffer) or self.eof:
                return
            self._compact()
            self._fill()

    def peek(self) -> str:
        self.skip_space()
        return self.buffer[self.position : self.position + 1]

    def take(self, expected: str) -> None:
        if self.peek() != expected:
            raise ArchiveError(f"Expected JSON delimiter {expected!r}")
        self.position += 1
        self.byte_position += 1

    def value(self) -> tuple[Any, int, int]:
        self.skip_space()
        self._compact()
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buffer, self.position)
                if end == len(self.buffer) and not self.eof:
                    self._fill()
                    continue
                start = self.byte_position
                length = len(self.buffer[self.position : end].encode("utf-8"))
                self.position = end
                self.byte_position += length
                return value, start, length
            except json.JSONDecodeError as exc:
                if self.eof:
                    raise ArchiveError(
                        f"Invalid or incomplete source JSON at {exc.lineno}:{exc.colno}"
                    ) from exc
                self._fill()

    def array_rows(self) -> Iterator[tuple[Any, int, int]]:
        self.take("[")
        if self.peek() == "]":
            self.take("]")
            return
        while True:
            yield self.value()
            char = self.peek()
            if char == "]":
                self.take("]")
                return
            self.take(",")

    def table_rows(self) -> Iterator[tuple[Any, int, int]]:
        leading_comma = self.peek() == ","
        if leading_comma:
            self.take(",")
        if self.peek() == "[":
            if leading_comma:
                raise ArchiveError("Unexpected leading comma before plain row array")
            self.parse_mode = "json_array"
            yield from self.array_rows()
        else:
            self.parse_mode = (
                "phpmyadmin_leading_comma" if leading_comma else "phpmyadmin_object"
            )
            self.take("{")
            data_seen = False
            if self.peek() != "}":
                while True:
                    key, _, _ = self.value()
                    if not isinstance(key, str):
                        raise ArchiveError("JSON object key must be a string")
                    self.take(":")
                    if key == "data":
                        if data_seen:
                            raise ArchiveError("Duplicate phpMyAdmin data member")
                        data_seen = True
                        yield from self.array_rows()
                    else:
                        self.value()
                    if self.peek() == "}":
                        break
                    self.take(",")
            self.take("}")
            if not data_seen:
                raise ArchiveError("Table wrapper lacks its row data array")
        if self.peek():
            raise ArchiveError("Unexpected content after source table")


class ArchiveIndex:
    def __init__(
        self,
        source_dir: str | Path = DEFAULT_SOURCE,
        index_path: str | Path | None = None,
    ):
        self.source_dir = Path(source_dir).resolve()
        self.index_path = Path(
            index_path or Path(__file__).with_name("archive-index.sqlite")
        ).resolve()
        if (
            self.source_dir == self.index_path.parent
            or self.source_dir in self.index_path.parents
        ):
            raise ArchiveError(
                "Candidate index must be stored outside the preserved source directory"
            )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if not self.index_path.is_file():
            raise ArchiveError("Archive index has not been built")
        connection = sqlite3.connect(
            self.index_path.as_uri() + "?mode=ro&immutable=1", uri=True
        )
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    def is_current(self) -> bool:
        try:
            with self.connect() as connection:
                metadata = dict(connection.execute("SELECT key,value FROM metadata"))
                if metadata.get("version") != str(INDEX_VERSION) or metadata.get(
                    "source"
                ) != str(self.source_dir):
                    return False
                files = connection.execute(
                    "SELECT name,bytes,mtime_ns FROM source_file"
                ).fetchall()
                if sorted(f["name"] for f in files) != sorted(
                    p.name for p in self.source_dir.glob("*.json")
                ):
                    return False
                return all(self._same_file(row) for row in files)
        except (OSError, sqlite3.Error, ArchiveError):
            return False

    def _same_file(self, row: Any) -> bool:
        stat = (self.source_dir / row["name"]).stat()
        return stat.st_size == row["bytes"] and str(stat.st_mtime_ns) == str(
            row["mtime_ns"]
        )

    def build(
        self, progress: Callable[[dict[str, Any]], None] | None = None
    ) -> dict[str, Any]:
        files = sorted(self.source_dir.glob("*.json"))
        if not files:
            raise ArchiveError("Preserved source directory has no JSON files")
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        if (
            shutil.disk_usage(self.index_path.parent).free - MAX_INDEX_BYTES
            < MIN_FREE_BYTES
        ):
            raise ArchiveError(
                "Building this candidate would consume the 1 GiB free-space reserve"
            )
        handle, temp_name = tempfile.mkstemp(
            prefix=self.index_path.name + ".candidate-", dir=self.index_path.parent
        )
        os.close(handle)
        candidate = Path(temp_name)
        connection = sqlite3.connect(candidate)
        labels: dict[tuple[str, str, str], tuple[int, str]] = {}
        counts = Counter()
        try:
            connection.executescript("""
                PRAGMA journal_mode=OFF;
                PRAGMA synchronous=OFF;
                PRAGMA temp_store=MEMORY;
                PRAGMA cache_size=-49152;
                CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID;
                CREATE TABLE source_file(
                    file_id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,table_name TEXT UNIQUE NOT NULL,
                    bytes INTEGER NOT NULL,mtime_ns TEXT NOT NULL,sha256 TEXT NOT NULL,
                    row_count INTEGER NOT NULL,columns_json TEXT NOT NULL,visibility TEXT NOT NULL,
                    parse_mode TEXT NOT NULL);
                CREATE TABLE raw_row(
                    file_id INTEGER NOT NULL,row_number INTEGER NOT NULL,start INTEGER NOT NULL,length INTEGER NOT NULL,
                    PRIMARY KEY(file_id,row_number)) WITHOUT ROWID;
                CREATE TABLE entity_ref(
                    entity_id TEXT NOT NULL,file_id INTEGER NOT NULL,row_number INTEGER NOT NULL,field TEXT NOT NULL,
                    PRIMARY KEY(entity_id,file_id,row_number,field)) WITHOUT ROWID;
                CREATE TABLE entity(
                    entity_id TEXT NOT NULL,family TEXT NOT NULL,title TEXT NOT NULL,search_text TEXT NOT NULL,
                    has_master INTEGER NOT NULL,PRIMARY KEY(entity_id,family)) WITHOUT ROWID;
                CREATE TABLE external_reference(
                    value TEXT NOT NULL,entity_id TEXT NOT NULL,
                    PRIMARY KEY(value,entity_id)) WITHOUT ROWID;
            """)
            connection.execute("BEGIN")
            for file_id, path in enumerate(files, 1):
                stat = path.stat()
                name = table_name(path.name)
                public = visibility(name)
                columns: set[str] = set()
                row_count = 0
                row_batch = []
                reference_batch = []
                master_batch = []
                if path.name == "mim_database.json":
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                    parse_mode = "incomplete_phpmyadmin_header"
                else:
                    cursor = JSONCursor(path)
                    try:
                        for value, start, length in cursor.table_rows():
                            if not isinstance(value, dict):
                                raise ArchiveError(
                                    f"Table {name} row {row_count} is not an object"
                                )
                            columns.update(value)
                            row_batch.append((file_id, row_count, start, length))
                            if public != "restricted":
                                reference_fields = REFERENCE_FIELDS.intersection(value)
                                if (
                                    name == "resolver"
                                    and str(value.get("redirectTarget", "")).isalnum()
                                ):
                                    reference_fields = reference_fields | {
                                        "redirectTarget"
                                    }
                                for field in sorted(reference_fields):
                                    identifier = value[field]
                                    if isinstance(identifier, str) and identifier != "":
                                        reference_batch.append(
                                            (identifier, file_id, row_count, field)
                                        )
                                identifier = value.get("F41")
                                if isinstance(identifier, str) and identifier != "":
                                    external = value.get("F45")
                                    if (
                                        name in {"konkordanz", "konkordanzBMLO"}
                                        and isinstance(external, str)
                                        and external
                                    ):
                                        connection.execute(
                                            "INSERT OR IGNORE INTO external_reference VALUES(?,?)",
                                            (external.casefold(), identifier),
                                        )
                                    if name in MASTER_FAMILIES:
                                        family = MASTER_FAMILIES[name]
                                        master_batch.append(
                                            (
                                                identifier,
                                                family,
                                                identifier,
                                                identifier.casefold(),
                                                1,
                                            )
                                        )
                                    self._collect_label(
                                        labels, name, identifier, value, row_count
                                    )
                            row_count += 1
                            if len(row_batch) >= 10000:
                                self._flush(
                                    connection, row_batch, reference_batch, master_batch
                                )
                                if candidate.stat().st_size > MAX_INDEX_BYTES:
                                    raise ArchiveError(
                                        "Candidate exceeded its 500 MiB size limit"
                                    )
                        self._flush(
                            connection, row_batch, reference_batch, master_batch
                        )
                        digest = cursor.hash.hexdigest()
                        parse_mode = cursor.parse_mode
                    finally:
                        cursor.close()
                after = path.stat()
                if (
                    stat.st_size != after.st_size
                    or stat.st_mtime_ns != after.st_mtime_ns
                ):
                    raise ArchiveError(f"Source changed while indexing {path.name}")
                connection.execute(
                    "INSERT INTO source_file VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        file_id,
                        path.name,
                        name,
                        stat.st_size,
                        str(stat.st_mtime_ns),
                        digest,
                        row_count,
                        json.dumps(sorted(columns), ensure_ascii=False),
                        public,
                        parse_mode,
                    ),
                )
                counts["rows"] += row_count
                counts[public + "_rows"] += row_count
                counts[public + "_tables"] += name != "mim_database"
                if progress:
                    progress(
                        {
                            "file": path.name,
                            "rows": row_count,
                            "completed_files": file_id,
                            "files": len(files),
                        }
                    )
            # Orphan reference IDs remain searchable and distinct from master rows.
            for row in connection.execute("SELECT DISTINCT entity_id FROM entity_ref"):
                identifier = row[0]
                family = infer_family(identifier)
                connection.execute(
                    "INSERT INTO entity SELECT ?,?,?,?,0 WHERE NOT EXISTS(SELECT 1 FROM entity WHERE entity_id=?)",
                    (identifier, family, identifier, identifier.casefold(), identifier),
                )
            title_batch = []
            for row in connection.execute("SELECT entity_id,family FROM entity"):
                identifier, family = row
                title = self._title(labels, identifier, family)
                title_batch.append(
                    (title, (identifier + " " + title).casefold(), identifier, family)
                )
                if len(title_batch) >= 10000:
                    connection.executemany(
                        "UPDATE entity SET title=?,search_text=? WHERE entity_id=? AND family=?",
                        title_batch,
                    )
                    title_batch.clear()
            connection.executemany(
                "UPDATE entity SET title=?,search_text=? WHERE entity_id=? AND family=?",
                title_batch,
            )
            connection.execute(
                "CREATE INDEX entity_family_title ON entity(family,title,entity_id)"
            )
            connection.executemany(
                "INSERT INTO metadata VALUES(?,?)",
                [
                    ("version", str(INDEX_VERSION)),
                    ("source", str(self.source_dir)),
                    ("counts", json.dumps(dict(counts))),
                    (
                        "reference_policy",
                        "Exact scalar native identifier fields; inverted xfast F41s lists are available as raw rows only",
                    ),
                ],
            )
            connection.commit()
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise ArchiveError("Candidate index failed its SQLite integrity check")
            connection.close()
            if candidate.stat().st_size > MAX_INDEX_BYTES:
                raise ArchiveError("Candidate exceeded its 500 MiB size limit")
            if shutil.disk_usage(candidate.parent).free < MIN_FREE_BYTES:
                raise ArchiveError("Candidate would leave less than 1 GiB free")
            with candidate.open("rb") as stream:
                os.fsync(stream.fileno())
            os.replace(candidate, self.index_path)
            return self.inventory()
        finally:
            connection.close()
            candidate.unlink(missing_ok=True)

    @staticmethod
    def _flush(
        connection: sqlite3.Connection, rows: list, refs: list, masters: list
    ) -> None:
        connection.executemany("INSERT INTO raw_row VALUES(?,?,?,?)", rows)
        connection.executemany("INSERT OR IGNORE INTO entity_ref VALUES(?,?,?,?)", refs)
        connection.executemany(
            "INSERT OR IGNORE INTO entity VALUES(?,?,?,?,?)", masters
        )
        rows.clear()
        refs.clear()
        masters.clear()

    @staticmethod
    def _collect_label(
        labels: dict, table: str, identifier: str, row: dict, row_number: int
    ) -> None:
        if table == "ereignis" and row.get("Art"):
            title = " · ".join(
                str(row[key]) for key in ("Art", "Ort", "F17") if row.get(key)
            )
            labels.setdefault((identifier, "eventa", "title"), (10000, title))
        spec = LABEL_FIELDS.get(table)
        if not spec:
            return
        family, kind, field, position_field = spec
        value = row.get(field)
        if not isinstance(value, str) or not value:
            return
        try:
            position = int(row.get(position_field) or 9999)
        except (ValueError, TypeError):
            position = 9999
        key = (identifier, family, kind)
        if key not in labels or position < labels[key][0]:
            labels[key] = (position, value)

    @staticmethod
    def _title(labels: dict, identifier: str, family: str) -> str:
        if family == "musici":
            parts = [
                labels.get((identifier, family, kind), (0, ""))[1]
                for kind in ("forename", "surname")
            ]
            return " ".join(part for part in parts if part).strip() or identifier
        return labels.get((identifier, family, "title"), (0, identifier))[1]

    def inventory(self) -> dict[str, Any]:
        with self.connect() as connection:
            tables = []
            for row in connection.execute("SELECT * FROM source_file ORDER BY name"):
                item = dict(row)
                item["columns"] = json.loads(item.pop("columns_json"))
                item["table"] = item.pop("table_name")
                item["rows"] = item["row_count"]
                item["available"] = (
                    item["visibility"] != "restricted"
                    and item["parse_mode"] != "incomplete_phpmyadmin_header"
                )
                item.pop("file_id")
                item.pop("mtime_ns")
                tables.append(item)
            counts = json.loads(
                connection.execute(
                    "SELECT value FROM metadata WHERE key='counts'"
                ).fetchone()[0]
            )
            families = [
                dict(row)
                for row in connection.execute(
                    "SELECT family,count(*) AS total,sum(has_master) AS masters FROM entity GROUP BY family ORDER BY family"
                )
            ]
            return {
                "version": INDEX_VERSION,
                "tables": tables,
                "files": len(tables),
                "bytes": sum(row["bytes"] for row in tables),
                "total": counts["rows"],
                "counts": counts,
                "families": families,
                "index_bytes": self.index_path.stat().st_size,
                "completeness": "All retained source files; upstream database completeness is unestablished",
                "reference_policy": "Exact scalar source fields; materialized xfast F41s lists are browsable as raw rows",
            }

    @staticmethod
    def _bounds(offset: int, limit: int, maximum: int = 200) -> tuple[int, int]:
        if (
            not isinstance(offset, int)
            or offset < 0
            or not isinstance(limit, int)
            or not 1 <= limit <= maximum
        ):
            raise ArchiveError(
                f"Pagination requires offset >= 0 and 1 <= limit <= {maximum}"
            )
        return offset, limit

    def _source(self, connection: sqlite3.Connection, table: str) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM source_file WHERE table_name=? OR name=?", (table, table)
        ).fetchone()
        if row is None:
            raise KeyError(table)
        if row["visibility"] == "restricted":
            raise RestrictedTableError(
                f"Table {row['table_name']} is restricted; its inventory remains available"
            )
        if not self._same_file(row):
            raise ArchiveError(
                f"Source {row['name']} changed after the index was built"
            )
        return row

    def _read_row(self, source: sqlite3.Row, start: int, length: int) -> Any:
        with (self.source_dir / source["name"]).open("rb") as stream:
            stream.seek(start)
            raw = stream.read(length)
        if len(raw) != length:
            raise ArchiveError("Source row bytes are incomplete")
        data = json.loads(raw)
        if source["visibility"] == "projected":
            return {key: data[key] for key in ("maior", "minor", "Typ") if key in data}
        return data

    def rows(self, table: str, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        offset, limit = self._bounds(offset, limit)
        with self.connect() as connection:
            source = self._source(connection, table)
            rows = connection.execute(
                "SELECT row_number,start,length FROM raw_row WHERE file_id=? AND row_number>=? ORDER BY row_number LIMIT ?",
                (source["file_id"], offset, limit),
            ).fetchall()
            return {
                "table": source["table_name"],
                "name": source["name"],
                "visibility": source["visibility"],
                "total": source["row_count"],
                "offset": offset,
                "limit": limit,
                "rows": [
                    {
                        "row": row["row_number"],
                        "data": self._read_row(source, row["start"], row["length"]),
                    }
                    for row in rows
                ],
            }

    def get_row(self, table: str, row_index: int) -> Any:
        page = self.rows(table, row_index, 1)
        if not page["rows"]:
            raise KeyError((table, row_index))
        return page["rows"][0]["data"]

    def raw_path(self, table: str) -> Path:
        with self.connect() as connection:
            source = self._source(connection, table)
            if source["visibility"] == "projected":
                raise RestrictedTableError(
                    f"Table {source['table_name']} includes protected file paths"
                )
            return self.source_dir / source["name"]

    def vocabulary(self) -> dict[str, list[dict[str, Any]]]:
        result = {}
        for table in VOCABULARY_TABLES:
            values = []
            offset = 0
            while True:
                page = self.rows(table, offset, 200)
                values.extend(row["data"] for row in page["rows"])
                offset += len(page["rows"])
                if offset >= page["total"]:
                    break
            result[table] = values
        return result

    def search(
        self, q: str = "", family: str = "", offset: int = 0, limit: int = 25
    ) -> dict[str, Any]:
        offset, limit = self._bounds(offset, limit)
        query = str(q).casefold()
        family = str(family).lower()
        clauses, parameters = [], []
        if query:
            clauses.append(
                "(instr(search_text,?)>0 OR entity_id IN (SELECT entity_id FROM external_reference WHERE value=?))"
            )
            parameters.extend((query, query))
        if family:
            clauses.append("family=?")
            parameters.append(family)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.connect() as connection:
            total = connection.execute(
                "SELECT count(*) FROM entity" + where, parameters
            ).fetchone()[0]
            rows = connection.execute(
                "SELECT entity_id AS id,family,title,has_master FROM entity"
                + where
                + " ORDER BY CASE WHEN entity_id=? THEN 0 ELSE 1 END,title,entity_id,family LIMIT ? OFFSET ?",
                (*parameters, q, limit, offset),
            ).fetchall()
            return {
                "q": q,
                "family": family,
                "total": total,
                "offset": offset,
                "limit": limit,
                "rows": [dict(row) for row in rows],
                "items": [dict(row) for row in rows],
            }

    def lookup(
        self, identifier: str, family: str | None = None
    ) -> dict[str, Any] | None:
        parameters: list[Any] = [identifier]
        where = " WHERE entity_id=?"
        if family:
            where += " AND family=?"
            parameters.append(family.lower())
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT entity_id AS id,family,title,has_master FROM entity"
                + where
                + " ORDER BY has_master DESC,family",
                parameters,
            ).fetchall()
        if not rows:
            return None
        result = dict(rows[0])
        result["ambiguous"] = len(rows) > 1
        result["families"] = [row["family"] for row in rows]
        if len(rows) > 1:
            result["alternatives"] = [dict(row) for row in rows]
        return result

    def entity(
        self,
        identifier: str,
        offset: int = 0,
        limit: int = 200,
        table: str | None = None,
        family: str | None = None,
    ) -> dict[str, Any]:
        offset, limit = self._bounds(offset, limit)
        identity = self.lookup(identifier, family)
        if identity is None:
            raise KeyError(identifier)
        with self.connect() as connection:
            where, parameters = "entity_id=?", [identifier]
            if table:
                source = self._source(connection, table)
                where += " AND file_id=?"
                parameters.append(source["file_id"])
            grouped = (
                "SELECT file_id,row_number,group_concat(field) AS fields FROM entity_ref WHERE "
                + where
                + " GROUP BY file_id,row_number"
            )
            total = connection.execute(
                "SELECT count(*) FROM (" + grouped + ")", parameters
            ).fetchone()[0]
            refs = connection.execute(
                grouped + " ORDER BY file_id,row_number LIMIT ? OFFSET ?",
                (*parameters, limit, offset),
            ).fetchall()
            result = []
            for ref in refs:
                source_name = connection.execute(
                    "SELECT table_name FROM source_file WHERE file_id=?",
                    (ref["file_id"],),
                ).fetchone()[0]
                source = self._source(connection, source_name)
                raw = connection.execute(
                    "SELECT start,length FROM raw_row WHERE file_id=? AND row_number=?",
                    (ref["file_id"], ref["row_number"]),
                ).fetchone()
                fields = sorted(ref["fields"].split(","))
                result.append(
                    {
                        "table": source_name,
                        "row": ref["row_number"],
                        "fields": fields,
                        "field": fields[0] if len(fields) == 1 else None,
                        "data": self._read_row(source, raw["start"], raw["length"]),
                    }
                )
            table_counts = [
                dict(row)
                for row in connection.execute(
                    "SELECT f.table_name AS table_name,count(DISTINCT r.row_number) AS total "
                    "FROM entity_ref r JOIN source_file f USING(file_id) WHERE r.entity_id=? "
                    "GROUP BY file_id ORDER BY f.table_name",
                    (identifier,),
                )
            ]
            return {
                **identity,
                "total": total,
                "offset": offset,
                "limit": limit,
                "table": table,
                "tables": table_counts,
                "refs": result,
                "rows": result,
                "reference_policy": "Exact scalar source identifiers; xfast F41s lists are raw-table-only",
            }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument(
        "--index", type=Path, default=Path(__file__).with_name("archive-index.sqlite")
    )
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    archive = ArchiveIndex(args.source, args.index)
    if args.rebuild or not archive.is_current():
        result = archive.build(lambda row: print(json.dumps(row), flush=True))
    else:
        result = archive.inventory()
    print(
        json.dumps(
            {
                key: result[key]
                for key in (
                    "files",
                    "bytes",
                    "total",
                    "counts",
                    "families",
                    "index_bytes",
                )
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
